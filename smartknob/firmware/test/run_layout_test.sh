#!/bin/sh
# Every knob menu label in the dashboard's menu.yaml must show in full on the round screen.
# usage: test/run_layout_test.sh [visible radius px ...]   (default: the firmware's default)
set -e
here=$(cd "$(dirname "$0")" && pwd)
menu=${MENU_YAML:-$here/../../../ranger-dashboard/src/knob/menu.yaml}
py=$here/../../../ranger-dashboard/.venv/bin/python
[ -x "$py" ] || py=python3
out=$(mktemp -d)
c++ -std=c++17 -O1 -Wall -I"$here/stub" "$here/layout_test.cpp" "$here/../src/layout.cpp" -o "$out/layout_test"
radii=${*:-$(sed -n 's/^static int16_t visible_r = \([0-9]*\);.*/\1/p' "$here/../src/display.cpp")}
[ -n "$radii" ] || { echo "no visible radius: pass one, or fix the visible_r pattern for display.cpp" >&2; exit 2; }
"$py" "$here/menu_labels.py" "$menu" | "$out/layout_test" $radii
