# shellcheck shell=sh
# Run only the bundled interpreter and packages: ignore host PYTHON* variables that could shadow them.
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE
export PYTHONNOUSERSITE=1
exec "{{ python-executable }}" -s "$APPDIR/noctalia-viewer/main.py" "$@"
