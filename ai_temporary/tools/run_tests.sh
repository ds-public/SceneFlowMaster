#!/bin/sh
# 試験をファイルごとに分け、同時に実行する。1 つでも失敗すれば 1 を返す。
cd "$(dirname "$0")/../.." || exit 1
out=ai_temporary/test_logs
mkdir -p "$out"
pids=
for file in ai_temporary/tests/test_*.py; do
	name=$(basename "$file" .py)
	.venv/Scripts/python.exe -m pytest -q "$file" > "$out/$name.log" 2>&1 &
	pids="$pids $!:$name"
done
failed=0
for item in $pids; do
	if wait "${item%%:*}"; then
		echo "${item#*:}: $(tail -n 1 "$out/${item#*:}.log")"
	else
		failed=1
		echo "${item#*:}: 失敗"
		tail -n "${LINES_SHOWN:-60}" "$out/${item#*:}.log"
	fi
done
exit $failed
