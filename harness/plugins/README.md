# Plugins

Plugins are optional extensions that do not belong in the base prompt. The starter ships none, so the core loop runs on the Python standard library.

A plugin may wrap a local tool. It may not override `./checks.sh`, the protected-file guard, or the human gates in `program.md`. Document any plugin you add with a short README in this directory and a line in `harness.yaml` if it becomes part of the base.
