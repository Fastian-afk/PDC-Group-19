.PHONY: all debug test bench sanitize colpack tables plots clean
all debug test bench sanitize colpack tables plots clean:
	$(MAKE) -C src $@

.PHONY: package
package:
	scripts/package_submission.sh "$(RESULTS_DIR)"
