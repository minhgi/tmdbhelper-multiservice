import sys
import threading
import xbmc
from collections import deque
from threading import Thread


class SafeThread(Thread):
    def __init__(self, target=None, args=None, kwargs=None):
        self._args = args or ()
        self._kwargs = kwargs or {}
        self._target = target
        super().__init__(target=self._target, args=self._args, kwargs=self._kwargs)

    def start(self):
        self._success = True
        try:
            return super().start()
        except RuntimeError:
            self._success = False

    def join(self, timeout=None):
        if self._success:
            return super().join(timeout=timeout)
        return self._target(*self._args, **self._kwargs)


class ParallelThread():
    thread_max = 0  # 0 is unlimited

    def __init__(self, items, func, *args, **kwargs):
        """ ContextManager for running parallel threads alongside another function
        with ParallelThread(items, func, *args, **kwargs) as pt:
            pass
            item_queue = pt.queue
        item_queue[x]  # to get returned items
        """
        self._mon = xbmc.Monitor()
        self.queue = [None] * len(items)
        self._pool = []
        self._exit = False
        todo = deque(enumerate(items))

        for _ in range(min(self.thread_max or len(items), len(items))):
            if not todo:  # the threads already running have taken everything
                break
            try:
                t = Thread(target=self._work, args=[todo, func, args, kwargs])
                t.start()
                self._pool.append(t)
            except RuntimeError as exc:
                self.kodi_log(f'ParallelThread: RUNTIME ERROR: UNABLE TO SPAWN THREAD {len(self._pool) + 1}\nREDUCE MAX THREAD COUNT\n{exc}', 1)
                self._work(todo, func, args, kwargs)  # this thread does what is left, next to those that did start
                break

    def _work(self, todo, func, args, kwargs):
        """ Take the next item until none is left. An item that fails is reported and leaves None; the others go on. """
        while not self._mon.abortRequested():
            try:
                x, i = todo.popleft()
            except IndexError:
                return
            try:
                self._threadwrapper(x, i, func, *args, **kwargs)
            except BaseException:
                threading.excepthook(threading.ExceptHookArgs((*sys.exc_info(), threading.current_thread())))

    def _threadwrapper(self, x, i, func, *args, **kwargs):
        self.queue[x] = func(i, *args, **kwargs)

    @staticmethod
    def kodi_log(msg, level=0):
        from jurialmunkey.logger import Logger
        Logger('[script.module.jurialmunkey]\n').kodi_log(msg, level)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, exc_traceback):
        for i in self._pool:
            if self._exit or self._mon.abortRequested():
                break
            i.join()
