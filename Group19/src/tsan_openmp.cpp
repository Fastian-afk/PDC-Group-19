// Diagnostic build only. Teach GCC TSan about the libgomp synchronization
// operations used by this project. Release builds call libgomp directly.
#include <mutex>

namespace
{
using Job = void (*)(void*);

struct Team
{
    Job job;
    void* arguments;
    std::mutex lifecycle;
    std::mutex barriers[2];
};

thread_local Team* team = nullptr;
thread_local unsigned phase = 0;
std::mutex launch;
std::mutex reduction;

void worker(void* data)
{
    auto* incoming = static_cast<Team*>(data);
    auto* previous = team;
    const auto previousPhase = phase;
    team = incoming;
    phase = 0;
    Job job;
    void* arguments;
    {
        // GOMP_parallel publishes arguments before invoking the team.
        std::lock_guard<std::mutex> lock(launch);
        job = team->job;
        arguments = team->arguments;
    }
    job(arguments);
    {
        // The actual GOMP_parallel join waits for every worker to return.
        std::lock_guard<std::mutex> lock(team->lifecycle);
    }
    team = previous;
    phase = previousPhase;
}

void rendezvous(void (*actualBarrier)())
{
    if (!team)
    {
        actualBarrier();
        return;
    }
    // Each worker publishes before the real rendezvous and acquires after it.
    // Alternating slots keeps the next barrier independent of this acquire.
    auto& epoch = team->barriers[phase++ % 2];
    {
        std::lock_guard<std::mutex> publish(epoch);
    }
    actualBarrier();
    {
        std::lock_guard<std::mutex> acquire(epoch);
    }
}
}

extern "C"
{
void __real_GOMP_parallel(Job, void*, unsigned, unsigned);
void __real_GOMP_barrier();
void __real_GOMP_loop_end();
void __real_GOMP_atomic_start();
void __real_GOMP_atomic_end();

void __wrap_GOMP_parallel(Job job, void* arguments, unsigned count, unsigned flags)
{
    Team context{job, arguments, {}, {}};
    {
        std::lock_guard<std::mutex> publish(launch);
    }
    __real_GOMP_parallel(worker, &context, count, flags);
    {
        std::lock_guard<std::mutex> acquire(context.lifecycle);
    }
}

void __wrap_GOMP_barrier() { rendezvous(__real_GOMP_barrier); }
void __wrap_GOMP_loop_end() { rendezvous(__real_GOMP_loop_end); }

void __wrap_GOMP_atomic_start()
{
    reduction.lock();
    __real_GOMP_atomic_start();
}

void __wrap_GOMP_atomic_end()
{
    __real_GOMP_atomic_end();
    reduction.unlock();
}
}
