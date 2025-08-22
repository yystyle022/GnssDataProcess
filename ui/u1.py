import asyncio
import multiprocessing as mp
import threading
import queue as qqueue
import time
from multiprocessing import queues
import serial_asyncio


async def listen_queue(queue,task):

    while True:
        try:
            item = queue.get(block=False)
            # 处理接收到的消息
            print("Received:", item)
            # 如果遇到特定条件，可以使用break退出循环
        except qqueue.Empty:
            print("Empty queue")
            break
    await asyncio.sleep(2)
    task.cancel()
    reader, writer = await serial_asyncio.open_serial_connection(url='COM6', baudrate=115200)
    while True:
        writer.write(b"adsdec")
        print(await reader.read(1024))
async def t2():
    reader, writer = await serial_asyncio.open_serial_connection(url='COM9', baudrate=115200)
    while True:
        writer.write(b"adsdec")
        await writer.drain()
        print(await reader.read(1024))
        print(await reader.readline())

def child_process(queue):
    loop = asyncio.get_event_loop()
    task = loop.create_task(t2())
    loop.run_until_complete(listen_queue(queue,task))

if __name__ == "__main__":
    queue = mp.Queue()
    process = mp.Process(target=child_process, args=(queue,))
    process.daemon=True
    process.start()
    for i in range(10):
        queue.put("Hello, world!")

    time.sleep(100)

