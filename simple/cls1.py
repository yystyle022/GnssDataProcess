import sys
import profile
from functools import reduce
from concurrent.futures import ThreadPoolExecutor

class decorator_handle(object):
    def __init__(self, func):
        self.func = func
        print(func)
    def __call__(self, *args, **kwargs):
        print('__call__')
        #return self.func(*args, **kwargs)


@decorator_handle('c1')
def test():
    print('test')

def t2():
    print(__name__)
    print(__file__)


if __name__ == '__main__':
    print(dir(t2))
    print(decorator_handle.__bases__)
    print(t2.__class__)
    print()
    print(reduce(lambda x, y: x + y, [1, 2, 3, 4, 5]))