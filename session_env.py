#!/usr/bin/env python3
import os, pty, sys, tty, termios, fcntl, select, shutil, signal, random

# --- Mapping tables (random) ---
chars = "`1234567890-=qwertyuiop[]\\asdfghjkl;'zxcvbnm,./~!@#$%^&*()_+QWERTYUIOP{}|ASDFGHJKL:\"ZXCVBNM<>?"
def build_map(chars):
    m = {}
    for i, c in enumerate(chars):
        m[c] = random.choice(chars)
        chars = chars.replace(m[c], "")
    return m

RAND = build_map(chars)

def translate(buf: bytes, enabled: bool, mapping=RAND) -> bytes:
    if not enabled:
        return buf
    out = bytearray()
    for b in buf:
        # Leave control bytes untouched (0–31, 127), plus ESC sequences
        if b < 0x20 or b == 0x7f:
            out.append(b)
            continue
        ch = chr(b)
        out.append(ord(mapping.get(ch, ch)))
    return bytes(out)

def set_nonblocking(fd, on=True):
    fl = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, fl | os.O_NONBLOCK if on else fl & ~os.O_NONBLOCK)

def raw_mode(fd):
    old = termios.tcgetattr(fd)
    tty.setraw(fd)
    return old

def restore_mode(fd, state):
    termios.tcsetattr(fd, termios.TCSADRAIN, state)

def default_shell():
    return os.environ.get("SHELL") or shutil.which("bash") or "/bin/sh"

def main():
    mapping = RAND
    enabled = True

    # Spawn the user's shell
    argv = [default_shell(), "-l"]
    pid, master_fd = pty.fork()
    if pid == 0:
        # Child: exec shell
        os.execv(argv[0], argv)

    # Parent: proxy between stdin and master_fd
    old_tty = raw_mode(sys.stdin.fileno())
    set_nonblocking(sys.stdin.fileno(), True)
    set_nonblocking(master_fd, True)

    try:
        while True:
            r, _, _ = select.select([sys.stdin.fileno(), master_fd], [], [])
            if sys.stdin.fileno() in r:
                try:
                    data = os.read(sys.stdin.fileno(), 4096)
                except BlockingIOError:
                    data = b""
                if not data:
                    # stdin closed (e.g., SSH hangup)
                    os.close(master_fd)
                    break

                data = translate(data, enabled, mapping)
                os.write(master_fd, data)

            if master_fd in r:
                try:
                    out = os.read(master_fd, 4096)
                except BlockingIOError:
                    out = b""
                if not out:
                    # child exited
                    break
                os.write(sys.stdout.fileno(), out)

    finally:
        restore_mode(sys.stdin.fileno(), old_tty)
        try:
            os.close(master_fd)
        except OSError:
            pass
        # Reap child if still around
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass

if __name__ == "__main__":
    # Handle SIGWINCH (resize) so child PTY tracks terminal size
    def _sigwinch(_signo, _frame):
        try:
            import struct
            s = fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\x00"*8)
            rows, cols, xp, yp = struct.unpack("HHHH", s)
            fcntl.ioctl(sys.stdout.fileno(), termios.TIOCSWINSZ, s)
        except Exception:
            pass
    signal.signal(signal.SIGWINCH, _sigwinch)
    main()
