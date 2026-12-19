import subprocess
import sys

res = subprocess.run([sys.executable, "stage-1/tests/test_server_item3.py"], capture_output=True, text=True)
print("STDOUT:")
print(res.stdout)
print("STDERR:")
print(res.stderr)
print(f"Exit code: {res.returncode}")
if res.returncode == 0:
    print("PASS")
sys.exit(res.returncode)
