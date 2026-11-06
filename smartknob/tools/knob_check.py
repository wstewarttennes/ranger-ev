"""Hardware check of the knob's motor alignment, over its serial port (stop the dashboard first,
it holds the port). Twitches the motor: hands off the knob while it runs.

    python3 knob_check.py /dev/ttyACM0            # status, then a forced failure + the retry
    python3 knob_check.py /dev/ttyACM0 --status   # just "?"

The forced failure is "a 0": an alignment at 0 V can't turn the rotor, which is exactly what a
hand on the knob (or a bump at startup) does to the real one. Old firmware stayed dead after
that (no clicks until a reboot); fixed firmware reports "foc fail" and its retry comes back
"foc ok" by itself within a few seconds. Exit 0 = recovered.
"""
import sys
import time

import serial


def lines(ser, seconds):
    end, buf = time.time() + seconds, b""
    while time.time() < end:
        buf += ser.read(ser.in_waiting or 1)
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            line = raw.decode(errors="replace").strip()
            if line and not line.startswith("pos "):
                yield line


def wait_for(ser, prefix, seconds):
    for line in lines(ser, seconds):
        print("  <", line)
        if line.startswith(prefix):
            return line
    return None


def main():
    port = sys.argv[1]
    # default DTR/RTS, never toggled: toggling them resets the ESP32-S3
    ser = serial.Serial(port, 115200, timeout=0.2)
    ser.write(b"?\n")
    status = wait_for(ser, "foc ", 3)
    print("status:", status)
    if "--status" in sys.argv:
        return 0 if status and status.startswith("foc ok") else 1
    print("forcing a failed alignment (a 0) ...")
    ser.write(b"a 0\n")
    failed = wait_for(ser, "foc ", 8)
    print("forced:", failed)
    if not (failed and failed.startswith("foc fail")):
        print("RED: the forced failure didn't register")
        return 1
    ser.write(b"?\n")
    print("still dead right after:", wait_for(ser, "foc ", 2))
    print("waiting for the firmware's own retry (hands off) ...")
    for line in lines(ser, 15):
        print("  <", line)
        if line.startswith("foc ok"):
            print("GREEN: recovered by itself:", line)
            return 0
        if line.startswith("foc fail"):
            print("  (retry failed, waiting for the next)")
    print("RED: still no torque 15s later")
    return 1


if __name__ == "__main__":
    sys.exit(main())
