import asyncio
import time
import aiofiles
from aiologger import Logger
from aiologger.formatters.base import Formatter
from aiologger.handlers.files import AsyncFileHandler

formatter = Formatter('[%(asctime)s] %(filename)s -> %(funcName)s line:%(lineno)d [%(levelname)s] %(message)s')


class DAsyncFileHandler(AsyncFileHandler):
    def __init__(self, filename):
        super().__init__(filename)
        self._file = None
        self._queue = asyncio.Queue()
        self._write_task = None
        self._buffer = []
        self._last_flush = time.time()
        self._buffer_size = 5  # 减小缓冲区大小
        self._flush_interval = 0.05  # 缩短刷新间隔
        self._initialization_lock = asyncio.Lock()
        self._closed = False

    async def _write_worker(self):
        """异步写入处理"""
        try:
            while not self._closed:
                try:
                    # 使用超时获取日志记录
                    try:
                        record = await asyncio.wait_for(self._queue.get(), timeout=0.1)
                    except asyncio.TimeoutError:
                        # 超时时也尝试刷新缓冲区
                        if self._buffer:
                            await self._flush_buffer()
                        continue

                    if record is None:
                        break

                    self._buffer.append(record)
                    current_time = time.time()

                    # 立即写入条件：缓冲满或间隔达到
                    if len(self._buffer) >= self._buffer_size or \
                            (current_time - self._last_flush) >= self._flush_interval:
                        await self._flush_buffer()

                except Exception as e:
                    print(f"写入错误: {e}")
                    await asyncio.sleep(0.05)
                    continue

        except asyncio.CancelledError:
            # 确保缓冲区数据写入
            if self._buffer:
                await self._flush_buffer()
        except Exception as e:
            print(f"写入工作器错误: {e}")

    async def _flush_buffer(self):
        """刷新缓冲区"""
        if not self._buffer:
            return

        try:
            async with aiofiles.open(self.absolute_file_path, 'a', encoding=self.encoding) as f:
                for rec in self._buffer:
                    msg = self.formatter.format(rec)
                    await f.write(msg + self.terminator)
                await f.flush()
            self._buffer.clear()
            self._last_flush = time.time()
        except Exception as e:
            print(f"刷新缓冲区错误: {e}")

    async def close(self):
        """关闭处理器"""
        if self._closed:
            return

        self._closed = True
        try:
            # 确保所有数据都被写入
            if self._buffer:
                await self._flush_buffer()
            await self._queue.put(None)
            if self._write_task:
                await asyncio.wait_for(self._write_task, timeout=1.0)
                self._write_task = None
        except Exception as e:
            print(f"关闭处理器错误: {e}")


class ReacordLog:
    def __init__(self, filename):
        self.handler = DAsyncFileHandler(filename=filename + '.log')
        self.handler.formatter = formatter
        self.logger = Logger(name=filename)
        self.logger.add_handler(self.handler)

        # 初始化状态值
        self.values = {
            'start_time': time.time(),
            'data_count': 0,
            'error_count': 0,
            'device': False,
            'service': False,
            'recv': 0,
            'rtcm': 0,
            'state': None,
            'age': None,
            'nsat': None
        }

        # 启动写入任务
        asyncio.create_task(self.handler._init_writer())
