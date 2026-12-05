# -*- coding: utf-8 -*-
"""跨进程 COM 互斥锁：所有 PowerPoint COM 操作（渲染/拼接）串行执行，避免排队打架。

用法：
  from com_lock import com_lock
  with com_lock(timeout=600):
      ...COM 操作...

锁文件：%TEMP%/dsh-ppt-com.lock；进程退出自动释放；超过 timeout 抛 TimeoutError。
"""
import contextlib
import msvcrt
import os
import tempfile
import time
from pathlib import Path

LOCK_PATH = Path(tempfile.gettempdir()) / 'dsh-ppt-com.lock'


@contextlib.contextmanager
def com_lock(timeout: float = 600.0, poll: float = 0.2):
    handle = open(LOCK_PATH, 'a+b')
    deadline = time.time() + timeout
    acquired = False
    handle.seek(0)
    try:
        while True:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                acquired = True
                break
            except OSError:
                if time.time() >= deadline:
                    raise TimeoutError('等待 COM 锁超时（%.0fs）：%s' % (timeout, LOCK_PATH))
                time.sleep(poll)
        handle.seek(0)
        handle.truncate()
        handle.write(('%d %s' % (os.getpid(), time.strftime('%H:%M:%S'))).encode('ascii'))
        handle.flush()
        yield
    finally:
        if acquired:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        handle.close()


def is_locked() -> bool:
    handle = open(LOCK_PATH, 'a+b')
    try:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return False
    except OSError:
        return True
    finally:
        handle.close()


if __name__ == '__main__':
    print('locked' if is_locked() else 'free')
