"""Chrome DevTools controls for a single-tab Voxl recording browser."""

from contextlib import contextmanager
import json
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

from websockets.sync.client import connect


class Browser:
    def __init__(self, port):
        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
            pages = [row for row in json.load(response) if row['type'] == 'page']
        if len(pages) != 1:
            raise RuntimeError("Open the signed viewer in a dedicated Chrome profile with one tab")
        self.socket = connect(pages[0]['webSocketDebuggerUrl'], open_timeout=5, close_timeout=2)
        self.sequence = 0
        self.worker = None
        self.paused = False

    def close(self):
        self.socket.close()

    def receive(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Timed out waiting for Chrome DevTools')
        message = json.loads(self.socket.recv(timeout=remaining))
        method = message.get('method')
        params = message.get('params', {})
        if method == 'Target.attachedToTarget':
            target = params['targetInfo']
            if target['type'] == 'worker' and urlsplit(target['url']).path.endswith('/worker.js'):
                self.worker = params['sessionId']
        elif method == 'Target.detachedFromTarget' and params['sessionId'] == self.worker:
            self.worker = None
            self.paused = False
        elif message.get('sessionId') == self.worker and method in ('Debugger.paused', 'Debugger.resumed'):
            self.paused = method == 'Debugger.paused'
        return message

    def send(self, method, params=None, session=None):
        self.sequence += 1
        request = {'id': self.sequence, 'method': method, 'params': params or {}}
        if session is not None:
            request['sessionId'] = session
        self.socket.send(json.dumps(request))
        deadline = time.monotonic() + 10
        while True:
            reply = self.receive(deadline)
            if reply.get('id') == self.sequence:
                if 'error' in reply:
                    raise RuntimeError(f"Chrome rejected {method}")
                return reply['result']

    def evaluate(self, expression):
        reply = self.send('Runtime.evaluate', {
            'expression': expression, 'returnByValue': True, 'awaitPromise': True,
        })
        if 'exceptionDetails' in reply:
            raise RuntimeError('The pilot could not run its script in the viewer tab')
        return reply['result'].get('value')

    @contextmanager
    def paused_video(self):
        self.send('Target.setAutoAttach', {
            'autoAttach': True, 'waitForDebuggerOnStart': False, 'flatten': True,
        })
        deadline = time.monotonic() + 5
        while self.worker is None:
            self.receive(deadline)
        worker = self.worker
        self.send('Debugger.enable', session=worker)
        try:
            self.send('Debugger.pause', session=worker)
            deadline = time.monotonic() + 5
            while not self.paused:
                self.receive(deadline)
            yield
        finally:
            try:
                if self.paused:
                    self.send('Debugger.resume', session=worker)
            finally:
                self.send('Debugger.disable', session=worker)
