# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

"""Bounded ordered writes for resumable component sequences."""
import collections
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import threading
import time

import numpy as np
import clid_parent_checkpoint as parents


def durable_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    print(f'Writing {path}', flush=True)
    with temporary.open('w') as stream:
        stream.write(parents.canonical_json(value))
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class OrderedWriter:
    def __init__(self, root, manifest, on_commit=None, capacity=2, max_bytes=None):
        self.root, self.manifest = Path(root), manifest
        self.on_commit = on_commit
        self.capacity = capacity
        if capacity < 1:
            raise ValueError('Writer capacity must be positive')
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='component-storage')
        self.pending = collections.deque()
        self.failure = None
        self.guard = threading.Lock()
        self.sizes = {str(p):p.stat().st_size for p in self.root.rglob('*') if p.is_file()}
        self.bytes = sum(self.sizes.values())
        self.reserved_bytes = 0
        self.max_bytes = max_bytes

    def account(self, paths):
        with self.guard:
            for path in paths:
                path = Path(path)
                size = path.stat().st_size if path.exists() else 0
                key = str(path)
                self.bytes += size - self.sizes.get(key, 0)
                self.sizes[key] = size
            return self.bytes

    def wait_for_slot(self):
        while self.pending and (len(self.pending) >= self.capacity or self.pending[0].done()):
            self.pending.popleft().result()
        if self.failure is not None:
            raise self.failure

    def submit(self, sample, arrays, metadata):
        self.wait_for_slot()
        # Deflate worst-case growth and archive headers fit within this bound.
        payload_bytes = sum(item.nbytes for value in arrays.values() for item in (value.values() if isinstance(value,dict) else (value,)))
        reservation = 2*payload_bytes + len(parents.canonical_json(metadata).encode()) + 1024*1024
        with self.guard:
            if self.max_bytes is not None and self.bytes + self.reserved_bytes + reservation > self.max_bytes:
                raise RuntimeError('Storage budget cannot accommodate the next queued position')
            self.reserved_bytes += reservation
        try:
            self.pending.append(self.executor.submit(self.commit_reserved, sample, arrays, metadata, reservation))
        except BaseException:
            with self.guard:
                self.reserved_bytes -= reservation
            raise

    def commit_reserved(self, sample, arrays, metadata, reservation):
        try:
            return self.commit(sample, arrays, metadata)
        finally:
            with self.guard:
                self.reserved_bytes -= reservation

    def commit(self, sample, arrays, metadata):
        if self.failure is not None:
            raise self.failure
        started = time.perf_counter()
        stage = self.root/'staging'/f'{sample["index"]:06d}'
        entries = {}
        try:
            stage.mkdir(parents=True)
            writing, hashing = 0.0, 0.0
            for name, value in arrays.items():
                suffix = '.npz' if isinstance(value, dict) else '.npy'
                path = stage/(name + suffix)
                tick = time.perf_counter()
                with path.open('wb') as stream:
                    if isinstance(value, dict):
                        np.savez_compressed(stream, **value)
                    else:
                        np.save(stream, value, allow_pickle=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                writing += time.perf_counter() - tick
                tick = time.perf_counter()
                entries[name] = {'path':f'frames/{sample["index"]:06d}/{path.name}', 'sha256':parents.sha256_file(path)}
                hashing += time.perf_counter() - tick
            metadata['storage_timing'] = {'encode_write_fsync_seconds':writing, 'hash_seconds':hashing}
            durable_json(stage/'metadata.json', metadata)
            entries['metadata'] = {'path':f'frames/{sample["index"]:06d}/metadata.json', 'sha256':parents.sha256_file(stage/'metadata.json')}
            final = self.root/'frames'/f'{sample["index"]:06d}'
            final.parent.mkdir(exist_ok=True)
            if final.exists():
                orphan = self.root/f'orphan-frame-{sample["index"]}-{time.time_ns()}'
                os.rename(final, orphan)
                with self.guard:
                    for name,size in list(self.sizes.items()):
                        path = Path(name)
                        if path.is_relative_to(final):
                            self.sizes[str(orphan/path.relative_to(final))] = size
                            del self.sizes[name]
            os.rename(stage, final)
            descriptor = os.open(final.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            if sample['index'] != len(self.manifest['frames']):
                raise ValueError('Writer commit is out of order')
            frame = dict(sample, artifacts=entries)
            self.manifest['frames'].append(frame)
            try:
                durable_json(self.root/'manifest.json', self.manifest)
            except BaseException:
                self.manifest['frames'].pop()
                raise
            paths = list(final.iterdir()) + [self.root/'manifest.json']
            self.account(paths)
            if self.on_commit is not None:
                self.on_commit(sample, metadata, time.perf_counter() - started, self.bytes)
        except BaseException as error:
            self.failure = error
            raise

    def drain(self):
        while self.pending:
            self.pending.popleft().result()

    def close(self):
        try:
            self.drain()
        finally:
            self.executor.shutdown(wait=True, cancel_futures=True)
