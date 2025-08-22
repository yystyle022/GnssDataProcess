from multiprocessing import Manager


class Basic:
    def __new__(cls, *args, **kwargs):
        print('BaseA.__new__',args,kwargs)
        return super().__new__(cls)

if __name__ == '__main__':
    m = Manager()
    d = m.dict()
    d.update({'a':1})
    a = Basic()