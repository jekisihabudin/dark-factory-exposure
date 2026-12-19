import subprocess
import sys

def run_tests():
    result = subprocess.run([sys.executable, "stage-1/tests/test_domain_store.py"], capture_output=True, text=True)
    print(result.stdout)
    print(result.stderr)
    if result.returncode == 0:
        print("PASS")
    sys.exit(result.returncode)

if __name__ == "__main__":
    run_tests()
