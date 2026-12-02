# Source before launching binaries. Use topology from the current process's CPU set.
export LC_ALL=C
export GCOLOR_AVAILABLE="$(nproc)"
export OMP_DYNAMIC=false
export OMP_PROC_BIND="${OMP_PROC_BIND:-close}"
if [[ -z "${OMP_PLACES:-}" ]]; then
    if [[ -e /sys/devices/system/cpu/cpu0/topology/core_id ]]; then
        OMP_PLACES=cores
    else
        OMP_PLACES=$(python3 -c 'import os; print(",".join("{%d}" % cpu for cpu in sorted(os.sched_getaffinity(0))))')
    fi
fi
export OMP_PLACES
# Count the distinct socket/core pairs exposed to this process, if Linux provides them.
if [[ -z "${GCOLOR_CORES:-}" ]]; then
    GCOLOR_CORES=$(python3 - <<'PY'
import os
from pathlib import Path
try:
    cores = set()
    for cpu in os.sched_getaffinity(0):
        topology = Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        cores.add(tuple((topology / f).read_text().strip() for f in ('physical_package_id', 'core_id')))
    print(len(cores) if all('-1' not in pair for pair in cores) else 'unknown')
except OSError:
    print('unknown')
PY
)
fi
export GCOLOR_CORES
