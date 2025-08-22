import uuid
from multiprocessing import Process, Manager

from core.convert import degree_to_dm

# print(degree_to_dm('degree','degrees_minute1s','12'))

class A:
    class B:
        s = 1

a=A()
b = A()
a.B.s=2
print(b.B.s)


class CurrentBackground(Process):
    def __init__(self,manager):
        super().__init__()

        self.pushqueue = manager.Queue()
        self.pullqueue = manager.Queue()
    def run(self):
        while True:
            task = self.pushqueue.get()
            if task is None:
                break
            self.pullqueue.put(task)
if __name__ == '__main__':
    m = Manager()
    t = CurrentBackground(m)
    t.start()
    while True:
        t.pushqueue.put(uuid.uuid4().hex)
        print(t.pullqueue.get())