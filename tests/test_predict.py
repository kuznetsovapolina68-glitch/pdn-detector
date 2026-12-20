"""Запуск: если воркер погиб, прогон завершается в основном процессе."""
import multiprocessing as mp
import os
import unittest
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stderr
from io import StringIO

from predict import _run


def _dying(x):
    if mp.parent_process() is not None:                # в воркере процесс обрывается без исключения
        os._exit(1)
    return x * 2


class Tests(unittest.TestCase):
    def test_sequential_fallback_after_worker_dies(self):
        with ProcessPoolExecutor(2) as pool, redirect_stderr(StringIO()):   # _run печатает трейсбек в stderr
            self.assertEqual(_run(pool, _dying, range(6)), [0, 2, 4, 6, 8, 10])


if __name__ == "__main__":
    unittest.main()
