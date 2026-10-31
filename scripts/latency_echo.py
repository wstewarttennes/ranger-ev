# keystroke echo latency: spawn a command in a pty, type chars, time until each comes back
import os, pty, sys, time, select, random, string
cmd = sys.argv[1:]
pid, fd = pty.fork()
if pid == 0:
    os.execvp(cmd[0], cmd)
import fcntl, termios, struct
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
def drain(t):
    end = time.time() + t; buf = b""
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.05)
        if r:
            try: buf += os.read(fd, 65536)
            except OSError: break
    return buf
drain(float(os.environ.get("WARM", "4")))
res = []
for i in range(15):
    c = random.choice("qzxjvk").encode()
    t0 = time.time(); os.write(fd, c); buf = b""
    while time.time() - t0 < 3:
        r, _, _ = select.select([fd], [], [], 0.01)
        if r:
            buf += os.read(fd, 65536)
            if c in buf: res.append((time.time() - t0) * 1000); break
    drain(0.2)
os.write(fd, b"\x03"); 
res.sort()
print(f"n={len(res)} p50={res[len(res)//2]:.0f}ms min={res[0]:.0f} max={res[-1]:.0f}" if res else "no echo")
os.kill(pid, 9)
