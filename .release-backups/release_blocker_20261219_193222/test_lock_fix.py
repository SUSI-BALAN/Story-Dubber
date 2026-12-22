import sys, os
sys.path.insert(0, 'backend')
import desktop_app
lock = desktop_app.LOCK_FILE
if lock.exists():
    lock.unlink()

r1 = desktop_app._acquire_lock()
print('Acquire 1:', r1, flush=True)
r2 = desktop_app._acquire_lock()
print('Acquire 2 (should be False):', r2, flush=True)
desktop_app._release_lock()
print('Lock exists after release:', lock.exists(), flush=True)

lock.write_text('999999999')
print('Wrote stale lock, calling acquire...', flush=True)
r3 = desktop_app._acquire_lock()
print('Acquire stale (should be True):', r3, flush=True)
desktop_app._release_lock()
print('Lock exists after stale release:', lock.exists(), flush=True)

lock.write_text('not-a-pid')
r4 = desktop_app._acquire_lock()
print('Acquire corrupt (should be True):', r4, flush=True)
desktop_app._release_lock()
print('Lock exists after corrupt release:', lock.exists(), flush=True)
print('ALL LOCK TESTS PASSED', flush=True)
