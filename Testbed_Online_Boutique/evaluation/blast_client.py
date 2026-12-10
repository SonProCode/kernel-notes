"""Runs INSIDE the actor Pod: one TCP connect attempt per target, JSON per line.

Targets come from argv as JSON: [{"service":..., "ip":..., "port":..., "kind":"real|closed"}].
No payload is sent; the socket is closed right after the handshake result.
"""
import json, socket, sys, time

targets = json.loads(sys.argv[1])
timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
for t in targets:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    begin = time.time_ns()
    try:
        s.connect((t['ip'], t['port']))
        result = 'connected'
    except socket.timeout:
        result = 'timeout'
    except ConnectionRefusedError:
        result = 'refused'
    except OSError as e:
        result = 'error:' + type(e).__name__
    finally:
        s.close()
    print(json.dumps({**t, 'result': result, 'started_ns': begin, 'ended_ns': time.time_ns()}), flush=True)
