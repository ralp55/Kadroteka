#!/bin/sh
cd -P "$(dirname "$0")" || exit 1
"./runtime/mac/bin/python" -I -B -S -X utf8 "./app/main.py" "$@"
result=$?
if [ "$result" -ne 0 ]; then
  printf '\nНажмите Enter, чтобы закрыть окно.\n'
  read -r ignored
fi
exit "$result"
