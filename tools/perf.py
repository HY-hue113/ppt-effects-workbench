# -*- coding: utf-8 -*-
"""轻量性能埋点：默认关闭，PPT_PERF=1 时才写入 <成品>.perf.json。

用法：
  from perf import Perf
  perf = Perf()
  with perf.stage('parse'):
      ...
  perf.count('pages', 43)
  perf.peak('page.max_ms', 812)
  perf.save(out_path)
"""
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path


def enabled() -> bool:
    return os.environ.get('PPT_PERF', '').strip() in ('1', 'true', 'yes', 'on')


class Perf:
    def __init__(self, force=None):
        self.enabled = enabled() if force is None else bool(force)
        self.stages = {}
        self.counters = {}
        self.peaks = {}

    @contextmanager
    def stage(self, name):
        if not self.enabled:
            yield
            return
        start = time.perf_counter()
        try:
            yield
        finally:
            cost = round((time.perf_counter() - start) * 1000, 1)
            self.stages[name] = round(float(self.stages.get(name, 0)) + cost, 1)

    def count(self, name, value=1):
        if not self.enabled:
            return
        self.counters[name] = int(self.counters.get(name, 0)) + int(value)

    def peak(self, name, value):
        if not self.enabled:
            return
        value = round(float(value), 1)
        self.peaks[name] = max(float(self.peaks.get(name, 0)), value)

    def as_dict(self) -> dict:
        return {'stages': self.stages, 'counters': self.counters, 'peaks': self.peaks}

    def save(self, output):
        if not self.enabled:
            return None
        target = Path(str(output) + '.perf.json')
        target.write_text(json.dumps({
            'generatedAt': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            **self.as_dict(),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        return target
