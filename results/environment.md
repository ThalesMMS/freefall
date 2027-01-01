# Reproducing the validation

Mac mini, Apple M4 Pro, macOS 27.2.1, Python 3.12.16 and Rust 1.98.1. Freefall 0.6.0 at `fa158a3` was the reference. Use separate checkouts with their own project dependencies. The offline comparison scripts require the Git objects shown in each draft. They need no inference server or credential.

The original full-suite command was `make ci BACKTRACKING=pr` with the project’s default pytest path. For a fresh run, use a neutral path to keep the checkout name from affecting the shell command inspected by the shutdown test.

```sh
tmp="$(mktemp -d -t ff-ci)"
export CARGO_TARGET_DIR="$tmp/cargo-target"
make ci BACKTRACKING=pr PYTEST_ARGS="-p no:cacheprovider --basetemp $tmp/tests"
```

The following checks can also be run separately.

```sh
make ci-lint ci-schema PYTEST_ARGS="-p no:cacheprovider --basetemp $tmp/schema"
make ci-swift
make ci-rust BACKTRACKING=pr
make ci-security
```

Coverage comes from the first Python run. The isolated retries did not modify the coverage data. For #585, the long run began before the final changes. Each Swift total excludes seven skipped cases. Three Rust timing checks skipped in debug ran in release mode. Clippy included the Windows target. There was no native Windows execution. The dependency checks may use online databases.

The recordings used an on-screen test panel with automated actions. Speech samples came from the macOS Samantha voice. Whisper base.en transcribed them locally. The vision model was Qwen3-VL 2B. The recording outputs and script reruns are separate executions. Their elapsed times can differ.
