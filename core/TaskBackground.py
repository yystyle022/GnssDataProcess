import os
import gc
import time
import uuid
import psutil
import asyncio
import logging
import aiofiles
import datetime
import threading
import concurrent.futures
from threading import Thread, Event
from queue import Queue, Empty
from config.config import LOGGIN_LEVEL
from core.recordlog import ReacordLog
from multiprocessing import Process
from core.utils import gen_ntriplogin, gga_ewc, STATE_D

logging.basicConfig(
    format="%(asctime)s - %(filename)s - %(funcName)s - %(levelname)s - %(lineno)d - %(message)s",
    level=getattr(logging, LOGGIN_LEVEL),
)

# 存储设备优先级信息的全局字典
device_priorities = {}

# 优化的设备配置
device_configs = {
    "default": {
        "read_size": 4096,  # 增加网络读取大小，减少读取次数
        "buffer_size": 8192,  # 增加缓冲区大小，提高网络数据处理效率
        "sleep_time": 0.001,
        "flush_interval": 16384,
        "log_interval": 100000,
        "write_delay": 0.05,  # 写入延迟时间
        "timeout_monitor": 1.0,
        "queue_maxsize": 200,  # 增加队列大小
        "serial_timeout": 0.1,  # 串口超时保持较短
        "network_timeout": 1.0,  # 网络超时增加到1秒，避免频繁超时
        "thread_queue_size": 500,  # 增加线程队列大小
        "high_priority": True,
        "max_memory_mb": 800,
        "parallel_startup": True,  # 并行启动
        "fast_shutdown": True,  # 快速关闭
        "network_retry_interval": 3.0,  # 网络重试间隔
        "network_health_check_interval": 10.0,  # 网络健康检查间隔
        "max_network_failures": 3,  # 最大网络失败次数
        "gga_only_mode": True,  # GGA专用模式
        "force_process_interval": 0.1,  # 强制处理间隔
    }
}


class NetworkMonitor:
    """网络状态监控器"""

    def __init__(self, config):
        self.config = config
        self.is_network_available = True  # 初始化为True，避免首次检查误报恢复
        self.last_check_time = 0
        self.consecutive_failures = 0
        self.max_failures = device_configs["default"]["max_network_failures"]
        self.check_interval = device_configs["default"]["network_health_check_interval"]
        self.last_success_time = 0
        self.network_down_time = None
        self.initial_check_done = False  # 标记是否已完成初始检查

    async def check_network_connectivity(self):
        """检查网络连通性"""
        try:
            # 检查是否能连接到指定服务器
            server = self.config.get("server", "8.8.8.8")
            port = int(self.config.get("server_port", 80))

            future = asyncio.open_connection(server, port)
            reader, writer = await asyncio.wait_for(future, timeout=5.0)

            writer.close()
            await writer.wait_closed()

            self.consecutive_failures = 0
            self.last_success_time = time.time()

            # 只有在已完成初始检查且之前网络不可用时才报告恢复
            if self.initial_check_done and not self.is_network_available:
                self.is_network_available = True
                self.network_down_time = None
                logging.info(f"网络连接已恢复: {server}:{port}")
            elif not self.initial_check_done:
                self.is_network_available = True
                self.initial_check_done = True
                logging.info(f"网络连接正常: {server}:{port}")

            return True

        except Exception as e:
            self.consecutive_failures += 1
            self.initial_check_done = True

            if self.is_network_available:
                self.is_network_available = False
                self.network_down_time = time.time()
                logging.warning(f"网络连接失败: {e}")

            if self.consecutive_failures >= self.max_failures:
                logging.error(f"网络连续失败 {self.consecutive_failures} 次")

            return False

    async def wait_for_network_recovery(self):
        """等待网络恢复"""
        while not self.is_network_available:
            await asyncio.sleep(2.0)
            await self.check_network_connectivity()

    def get_network_status(self):
        """获取网络状态信息"""
        return {
            "is_available": self.is_network_available,
            "consecutive_failures": self.consecutive_failures,
            "last_success_time": self.last_success_time,
            "network_down_time": self.network_down_time,
            "down_duration": (
                time.time() - self.network_down_time if self.network_down_time else 0
            ),
        }


class MemoryMonitor:
    """内存监控器"""

    def __init__(self, max_memory_mb=800):
        self.max_memory_mb = max_memory_mb
        self.last_gc_time = time.time()
        self.baseline_memory = None
        self.warning_threshold = max_memory_mb * 0.8
        self.critical_threshold = max_memory_mb
        self.last_warning_time = 0
        self.warning_interval = 60  # 增加警告间隔

        try:
            process = psutil.Process()
            self.baseline_memory = process.memory_info().rss / 1024 / 1024
            logging.info(f"基线内存使用: {self.baseline_memory:.2f}MB")
        except:
            self.baseline_memory = 0

    def check_memory(self):
        """检查内存使用情况 - 解决垃圾回收阻塞问题"""
        try:
            process = psutil.Process()
            current_memory = process.memory_info().rss / 1024 / 1024
            current_time = time.time()

            if current_memory > self.critical_threshold:
                if current_time - self.last_warning_time > self.warning_interval:
                    logging.error(f"内存使用过高: {current_memory:.2f}MB")
                    self.last_warning_time = current_time
                    # 使用后台线程执行垃圾回收，避免阻塞主线程
                    import threading

                    threading.Thread(target=gc.collect, daemon=True).start()
                return False

            # 大幅减少垃圾回收频率，从60秒增加到300秒（5分钟）
            # 并且使用后台线程执行，完全不阻塞主线程
            if current_time - self.last_gc_time > 300:
                import threading

                threading.Thread(target=gc.collect, daemon=True).start()
                self.last_gc_time = current_time

            return True
        except Exception as e:
            logging.error(f"内存检查错误: {e}")
            return True


class UnifiedHighPerformanceReader:
    """统一的高性能读取器 - 支持串口和网络模式"""

    def __init__(self, device_config, logger, mode="serial"):
        self.device_config = device_config
        self.logger = logger
        self.mode = mode  # "serial" 或 "network"
        self.data_queue = Queue(maxsize=device_config["thread_queue_size"])
        self.rtcm_queue = (
            Queue(maxsize=device_config["thread_queue_size"])
            if mode == "network"
            else None
        )
        self.device_port = None
        self.network_reader = None
        self.network_writer = None
        self.running = False
        self.threads = []
        self.stop_event = Event()
        self.error_count = 0
        self.read_count = 0
        self.stopped = False
        self.sync_logger = logging.getLogger(f"UHPReader-{mode}-{id(self)}")
        self.memory_monitor = MemoryMonitor(device_config.get("max_memory_mb", 800))
        self.last_gga_time = time.time()
        self.rtcm_count = 0
        self.network_error_count = 0  # 网络错误计数
        self.last_network_data_time = time.time()  # 最后收到网络数据的时间

        # 串口写入错误处理相关
        self.serial_write_error_count = 0
        self.serial_write_paused = False
        self.last_serial_error_time = 0
        self.serial_health_check_interval = 10  # 串口健康检查间隔(秒)

    def start_serial(self, serial_port):
        """启动串口模式"""
        self.device_port = serial_port
        self.mode = "serial"
        self._start_threads()

    def start_network(self, device_port, network_reader, network_writer, main_loop):
        """启动网络模式"""
        self.device_port = device_port
        self.network_reader = network_reader
        self.network_writer = network_writer
        self.main_loop = main_loop  # 保存主事件循环引用
        self.mode = "network"
        self.network_error_count = 0
        self.last_network_data_time = time.time()

        # 如果还没有运行，启动设备读取
        if not self.running:
            self._start_threads()
        elif network_reader and network_writer:
            # 如果已经在运行且有网络连接，添加网络功能
            self._add_network_functionality(network_reader, network_writer, main_loop)

    def _start_threads(self):
        """启动读取线程"""
        if self.running:
            return

        self.running = True
        self.stopped = False
        self.stop_event.clear()

        # 设备数据读取线程（总是启动）
        device_thread = Thread(target=self._device_read_thread, daemon=True)
        device_thread.start()
        self.threads.append(device_thread)

        # 网络模式下，如果有网络连接才启动RTCM读取线程
        if self.mode == "network" and self.network_reader:
            rtcm_thread = Thread(target=self._rtcm_read_thread, daemon=True)
            rtcm_thread.start()
            self.threads.append(rtcm_thread)

        self.sync_logger.info(f"{self.mode}模式高性能读取器已启动")

    def _add_network_functionality(self, network_reader, network_writer, main_loop):
        """为已运行的设备读取器添加网络功能"""
        if self.mode == "network" and self.running:
            self.network_reader = network_reader
            self.network_writer = network_writer
            self.main_loop = main_loop
            self.network_error_count = 0
            self.last_network_data_time = time.time()
            
            # 重置读取锁，防止旧的锁状态影响新的连接
            if hasattr(self, '_read_lock'):
                self._read_lock = threading.Lock()

            # 重新创建RTCM队列
            if not self.rtcm_queue:
                self.rtcm_queue = Queue(maxsize=self.device_config["thread_queue_size"])

            # 启动RTCM读取线程
            if network_reader and not any(
                "rtcm" in str(t._target) for t in self.threads if hasattr(t, "_target")
            ):
                # 确保没有正在运行的RTCM线程
                rtcm_threads = [t for t in self.threads if hasattr(t, "_target") and "rtcm" in str(t._target)]
                for t in rtcm_threads:
                    if t.is_alive():
                        self.sync_logger.info("已有RTCM线程运行，不重复创建")
                        return
                
                # 创建新的RTCM线程
                self.sync_logger.info("创建新的RTCM读取线程")
                rtcm_thread = Thread(target=self._rtcm_read_thread, daemon=True)
                rtcm_thread.start()
                self.threads.append(rtcm_thread)

            self.sync_logger.info("网络功能已恢复")

    def stop(self):
        """停止读取线程"""
        if self.stopped:
            return

        self.sync_logger.info("正在停止高性能读取器...")
        self.running = False
        self.stop_event.set()

        # 清空队列
        self._clear_queues()

        # 等待所有线程结束
        for thread in self.threads:
            if thread.is_alive():
                thread.join(timeout=1.0)  # 减少等待时间

        # 关闭连接
        self._close_connections()

        self.stopped = True
        self.sync_logger.info("高性能读取器已停止")

    def _clear_queues(self):
        """清空所有队列"""
        try:
            while not self.data_queue.empty():
                try:
                    self.data_queue.get_nowait()
                except Empty:
                    break
        except:
            pass

        if self.rtcm_queue:
            try:
                while not self.rtcm_queue.empty():
                    try:
                        self.rtcm_queue.get_nowait()
                    except Empty:
                        break
            except:
                pass

    def _close_connections(self):
        """关闭连接"""
        if self.device_port:
            try:
                if hasattr(self.device_port, "close"):
                    self.device_port.close()
            except Exception as e:
                self.sync_logger.error(f"关闭设备端口失败: {e}")

        self._cleanup_network_connection()

    def _cleanup_network_connection(self):
        """清理网络连接"""
        if self.network_writer:
            try:
                self.network_writer.close()
            except Exception as e:
                self.sync_logger.error(f"关闭网络连接失败: {e}")

        if self.network_reader:
            try:
                # 标记reader为无效状态
                self.network_reader = None
            except Exception as e:
                self.sync_logger.error(f"清理网络读取器失败: {e}")

        # 重置网络状态
        self.network_writer = None
        self.network_reader = None
        self.network_error_count += 1
        self.sync_logger.info("网络连接已清理")

    def _device_read_thread(self):
        """设备数据读取线程"""
        if os.name == "nt":
            try:
                import ctypes

                ctypes.windll.kernel32.SetThreadPriority(
                    ctypes.windll.kernel32.GetCurrentThread(), 1
                )
            except:
                pass

        data_buffer = bytearray()
        buffer_max_size = self.device_config["buffer_size"]
        memory_check_counter = 0
        last_process_time = time.time()
        process_interval = 0.1  # 100ms强制处理一次缓冲区
        no_data_count = 0
        max_no_data_count = 100  # 最大无数据计数

        self.sync_logger.info("设备读取线程已启动")

        while self.running and not self.stop_event.is_set():
            try:
                memory_check_counter += 1
                # 大幅减少内存检查频率，从每10000次减少到每200000次
                # 这样可以显著减少内存检查对主线程的影响
                if memory_check_counter % 200000 == 0:
                    if not self.memory_monitor.check_memory():
                        if len(data_buffer) > buffer_max_size * 2:
                            data_buffer = data_buffer[-buffer_max_size:]

                if not self.device_port:
                    time.sleep(0.01)
                    continue

                try:
                    if (
                        hasattr(self.device_port, "is_open")
                        and not self.device_port.is_open
                    ):
                        self.sync_logger.warning("串口已关闭")
                        break

                    # 尝试读取数据
                    data = self.device_port.read(self.device_config["read_size"])
                    current_time = time.time()

                    if data:
                        self.read_count += 1
                        self.error_count = 0
                        no_data_count = 0
                        data_buffer.extend(data)

                        # 立即处理任何包含换行符的数据（可能是完整的NMEA语句）
                        if b"\n" in data or b"\r" in data:
                            self._process_device_data(bytes(data_buffer))
                            data_buffer.clear()
                            last_process_time = current_time
                        # 当缓冲区达到一定大小时处理数据
                        elif len(data_buffer) >= buffer_max_size:
                            self._process_device_data(bytes(data_buffer))
                            data_buffer.clear()
                            last_process_time = current_time
                        # 定时强制处理缓冲区（防止小数据包丢失）
                        elif current_time - last_process_time > process_interval:
                            if data_buffer:
                                self._process_device_data(bytes(data_buffer))
                                data_buffer.clear()
                            last_process_time = current_time

                    else:
                        no_data_count += 1
                        # 如果长时间没有数据，检查是否有未处理的缓冲区数据
                        if no_data_count > max_no_data_count:
                            if data_buffer:
                                self.sync_logger.debug(
                                    f"处理延迟数据: {len(data_buffer)} 字节"
                                )
                                self._process_device_data(bytes(data_buffer))
                                data_buffer.clear()
                            no_data_count = 0

                        # 定时强制处理缓冲区
                        if current_time - last_process_time > process_interval:
                            if data_buffer:
                                self._process_device_data(bytes(data_buffer))
                                data_buffer.clear()
                            last_process_time = current_time

                        time.sleep(0.001)

                except Exception as e:
                    self.error_count += 1
                    if self.error_count > 50:
                        self.sync_logger.error(f"设备读取错误过多: {e}")
                        break
                    elif self.error_count % 10 == 1:  # 每10次错误记录一次
                        self.sync_logger.warning(
                            f"设备读取错误 (第{self.error_count}次): {e}"
                        )
                    time.sleep(0.01)

            except Exception as e:
                self.sync_logger.error(f"设备读取线程错误: {e}")
                time.sleep(0.01)

        # 处理剩余数据
        if data_buffer:
            self.sync_logger.info(f"处理剩余数据: {len(data_buffer)} 字节")
            self._process_device_data(bytes(data_buffer))

        self.sync_logger.info("设备读取线程已退出")

    def _rtcm_read_thread(self):
        """RTCM数据读取线程 - 仅网络模式，修复事件循环问题"""
        if not self.network_reader or not self.main_loop:
            return

        rtcm_buffer = bytearray()
        buffer_max_size = self.device_config["buffer_size"]

        # 创建线程池执行器
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        consecutive_timeouts = 0
        max_consecutive_timeouts = 10  # 最大连续超时次数
        last_warning_time = 0  # 上次警告时间
        warning_interval = 5.0  # 警告间隔（秒）
        
        # 添加读取锁，防止并发读取导致错误
        self._read_lock = threading.Lock()

        def sync_read():
            """优化的同步读取函数 - 减少超时，增加数据读取效率"""
            try:
                # 检查网络连接是否有效
                if not self.network_reader or not self.main_loop:
                    return None

                # 检查连接是否已关闭或无效
                try:
                    if (
                        hasattr(self.network_reader, "at_eof")
                        and self.network_reader.at_eof()
                    ):
                        self.sync_logger.debug("网络连接已EOF，停止读取")
                        return None
                except Exception:
                    # 连接可能已经无效
                    return None

                # 使用锁确保同一时间只有一个读取操作
                with self._read_lock:
                    # 使用更长的超时时间避免频繁超时导致数据丢失
                    # 网络数据流可能有间歇，0.1秒太短
                    network_timeout = 1.0  # 增加到1秒
                    future = asyncio.run_coroutine_threadsafe(
                        asyncio.wait_for(
                            self.network_reader.read(self.device_config["read_size"]),
                            timeout=network_timeout,
                        ),
                        self.main_loop,
                    )
                    return future.result(timeout=network_timeout + 0.2)
            except concurrent.futures.TimeoutError:
                return None
            except (ConnectionResetError, ConnectionAbortedError, OSError) as e:
                # Windows网络连接中断错误
                error_code = str(e)
                if "10053" in error_code or "10054" in error_code:
                    self.sync_logger.debug(f"网络连接已断开，停止读取: {e}")
                    # 清理连接但不记录错误
                    self.network_reader = None
                    self.network_writer = None
                else:
                    self.sync_logger.warning(f"网络读取错误: {e}")
                return None
            except Exception as e:
                error_str = str(e)
                if "10053" in error_str or "10054" in error_str or "连接" in error_str:
                    self.sync_logger.debug(f"网络连接问题，停止读取: {e}")
                    # 清理连接
                    self.network_reader = None
                    self.network_writer = None
                else:
                    self.sync_logger.error(f"同步读取错误: {e}")
                return None

        while self.running and not self.stop_event.is_set():
            try:
                # 减少连接状态检查频率，避免过度检查影响性能
                connection_check_counter = (
                    getattr(self, "_connection_check_counter", 0) + 1
                )
                self._connection_check_counter = connection_check_counter

                # 只在必要时检查网络连接状态
                if connection_check_counter % 100 == 0:  # 每100次循环检查一次
                    if not self.network_reader or not self.network_writer:
                        self.sync_logger.info("网络连接无效，RTCM读取线程准备退出")
                        time.sleep(0.5)
                        # 如果连接持续无效超过5秒，退出线程
                        invalid_count = getattr(self, "_invalid_count", 0) + 1
                        self._invalid_count = invalid_count
                        if invalid_count > 10:  # 5秒
                            self.sync_logger.info(
                                "网络连接长时间无效，RTCM读取线程退出"
                            )
                            break
                        continue
                    else:
                        # 重置无效计数
                        self._invalid_count = 0

                    # 检查连接是否已关闭
                    try:
                        if (
                            hasattr(self.network_writer, "is_closing")
                            and self.network_writer.is_closing()
                        ):
                            self.sync_logger.info("网络写入器已关闭，RTCM读取线程退出")
                            break
                        if (
                            hasattr(self.network_reader, "at_eof")
                            and self.network_reader.at_eof()
                        ):
                            self.sync_logger.info("网络读取器已EOF，RTCM读取线程退出")
                            break
                    except Exception:
                        # 连接状态检查失败，可能连接已断开
                        self.sync_logger.info("网络连接状态检查失败，RTCM读取线程退出")
                        break

                # 使用线程池执行器来避免阻塞，但增加超时时间
                try:
                    data = executor.submit(sync_read).result(
                        timeout=1.2
                    )  # 增加超时时间
                except concurrent.futures.TimeoutError:
                    consecutive_timeouts += 1
                    if consecutive_timeouts > max_consecutive_timeouts:
                        current_time = time.time()
                        if current_time - last_warning_time > warning_interval:
                            self.sync_logger.warning(
                                f"网络读取连续超时 {consecutive_timeouts} 次，可能网络断开"
                            )
                            last_warning_time = current_time
                        self.network_error_count += 1
                        consecutive_timeouts = 0
                    continue

                if data:
                    consecutive_timeouts = 0
                    self.network_error_count = 0
                    self.last_network_data_time = time.time()
                    self.rtcm_count += len(data)
                    rtcm_buffer.extend(data)

                    # 批量写入RTCM数据到设备，提高效率
                    if self.device_port:
                        try:
                            # 减少串口状态检查频率
                            if connection_check_counter % 50 == 0:  # 每50次循环检查一次
                                if (
                                    hasattr(self.device_port, "is_open")
                                    and not self.device_port.is_open
                                ):
                                    self.sync_logger.warning("串口已关闭，跳过RTCM写入")
                                    continue

                            self.device_port.write(data)
                            # 写入成功，重置错误计数
                            if hasattr(self, "serial_write_error_count"):
                                self.serial_write_error_count = 0
                            if hasattr(self, "serial_write_paused"):
                                self.serial_write_paused = False

                        except (PermissionError, OSError) as e:
                            # 初始化错误计数器
                            if not hasattr(self, "serial_write_error_count"):
                                self.serial_write_error_count = 0
                            if not hasattr(self, "serial_write_paused"):
                                self.serial_write_paused = False
                            if not hasattr(self, "last_serial_error_time"):
                                self.last_serial_error_time = 0

                            self.serial_write_error_count += 1
                            current_time = time.time()

                            # 如果是权限错误，可能是串口被占用或设备断开
                            if (
                                "拒绝访问" in str(e)
                                or "设备不识别" in str(e)
                                or "WriteFile failed" in str(e)
                            ):
                                # 减少错误日志频率，每10次错误记录一次
                                if self.serial_write_error_count % 10 == 1:
                                    self.sync_logger.warning(
                                        f"串口可能被占用或设备断开 (错误计数: {self.serial_write_error_count}): {e}"
                                    )

                                # 连续出错超过50次则暂停写入
                                if self.serial_write_error_count > 50:
                                    if not self.serial_write_paused:
                                        self.sync_logger.error(
                                            "RTCM写入错误过多，暂停写入30秒，等待设备恢复"
                                        )
                                        self.serial_write_paused = True
                                        self.last_serial_error_time = current_time

                                    # 检查是否可以恢复写入
                                    if current_time - self.last_serial_error_time > 30:
                                        self.serial_write_paused = False
                                        self.serial_write_error_count = 0
                                        self.sync_logger.info("尝试恢复串口写入")
                                    else:
                                        # 暂停期间跳过写入
                                        continue

                                time.sleep(0.1)
                            else:
                                # 其他类型的OSError
                                if current_time - self.last_serial_error_time > 5:
                                    self.sync_logger.error(f"串口写入失败: {e}")
                                    self.last_serial_error_time = current_time

                        except Exception as e:
                            # 其他异常
                            if not hasattr(self, "last_serial_error_time"):
                                self.last_serial_error_time = 0
                            current_time = time.time()
                            if current_time - self.last_serial_error_time > 5:
                                self.sync_logger.error(f"串口写入异常: {e}")
                                self.last_serial_error_time = current_time

                    # 优化缓冲区处理：减少频繁的小数据包写入队列
                    # 当缓冲区达到一定大小或超过时间间隔时才写入队列
                    current_time = time.time()
                    should_flush = False

                    if len(rtcm_buffer) >= buffer_max_size:
                        should_flush = True
                    elif not hasattr(self, "_last_rtcm_flush_time"):
                        self._last_rtcm_flush_time = current_time
                        should_flush = True
                    elif (
                        current_time - self._last_rtcm_flush_time > 0.5
                    ):  # 500ms强制写入
                        should_flush = True

                    if should_flush and self.rtcm_queue and not self.rtcm_queue.full():
                        try:
                            self.rtcm_queue.put_nowait(bytes(rtcm_buffer))
                            rtcm_buffer.clear()
                            self._last_rtcm_flush_time = current_time
                        except:
                            pass
                else:
                    consecutive_timeouts += 1
                    if consecutive_timeouts > max_consecutive_timeouts:
                        current_time = time.time()
                        if current_time - last_warning_time > warning_interval:
                            self.sync_logger.warning(
                                f"网络数据流可能中断，连续超时 {consecutive_timeouts} 次"
                            )
                            last_warning_time = current_time
                        self.network_error_count += 1
                        consecutive_timeouts = 0
                        # 网络中断时，暂停更长时间，减少无效检查
                        time.sleep(0.1)
                    else:
                        # 减少无数据时的CPU占用
                        time.sleep(0.005)  # 5ms

            except Exception as e:
                self.sync_logger.error(f"RTCM读取线程错误: {e}")
                self.network_error_count += 1
                time.sleep(0.01)

        # 处理剩余数据
        if rtcm_buffer and self.rtcm_queue:
            try:
                self.rtcm_queue.put_nowait(bytes(rtcm_buffer))
            except:
                pass

        # 关闭线程池
        executor.shutdown(wait=False)
        self.sync_logger.info("RTCM读取线程已退出")

    def _process_device_data(self, data):
        """处理设备数据"""
        if not data:
            return

        # 如果队列满了，清理一些旧数据而不是丢弃新数据
        while self.data_queue.full():
            try:
                self.data_queue.get_nowait()
            except Empty:
                break

        try:
            self.data_queue.put_nowait(data)
            # 记录处理的数据量用于调试
            if len(data) > 0:
                self.sync_logger.debug(f"处理数据: {len(data)} 字节")
        except Exception as e:
            self.sync_logger.warning(f"数据队列处理失败: {e}")
            pass

    async def get_device_data(self, timeout=0.1):
        """异步获取设备数据"""
        if self.stopped:
            return None
        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                None, lambda: self.data_queue.get(timeout=timeout)
            )
        except:
            return None

    async def get_rtcm_data(self, timeout=0.1):
        """异步获取RTCM数据"""
        if self.stopped or not self.rtcm_queue:
            return None
        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                None, lambda: self.rtcm_queue.get(timeout=timeout)
            )
        except:
            return None

    def get_device_data_nowait(self):
        """非阻塞获取设备数据"""
        if self.stopped:
            return None
        try:
            return self.data_queue.get_nowait()
        except Empty:
            return None

    def get_rtcm_data_nowait(self):
        """非阻塞获取RTCM数据"""
        if self.stopped or not self.rtcm_queue:
            return None
        try:
            return self.rtcm_queue.get_nowait()
        except Empty:
            return None

    async def send_gga(self, gga_data):
        """发送GGA数据到服务器"""
        if self.mode == "network" and self.network_writer:
            try:
                # 检查连接是否有效
                if (
                    hasattr(self.network_writer, "is_closing")
                    and self.network_writer.is_closing()
                ):
                    self.sync_logger.debug("网络连接已关闭，跳过GGA发送")
                    return False

                self.network_writer.write(gga_data)
                await self.network_writer.drain()
                self.last_gga_time = time.time()
                self.network_error_count = 0  # 重置错误计数
                return True
            except (ConnectionResetError, ConnectionAbortedError, OSError) as e:
                # Windows网络连接中断错误
                error_code = str(e)
                if "10053" in error_code or "10054" in error_code:
                    self.sync_logger.debug(f"网络连接已断开，停止GGA发送: {e}")
                else:
                    self.sync_logger.warning(f"网络连接断开: {e}")
                self._cleanup_network_connection()
                return False
            except Exception as e:
                error_str = str(e)
                if "10053" in error_str or "10054" in error_str or "连接" in error_str:
                    self.sync_logger.debug(f"GGA发送连接问题: {e}")
                    self._cleanup_network_connection()
                else:
                    self.sync_logger.error(f"发送GGA失败: {e}")
                    self.network_error_count += 1
                return False
        # 网络模式下没有连接时，不发送但不报错
        return self.mode != "network"

    def is_device_healthy(self):
        """检查设备串口是否健康"""
        if not self.device_port:
            return False

        try:
            # 检查串口是否仍然打开
            if hasattr(self.device_port, "is_open") and not self.device_port.is_open:
                return False

            # 检查设备错误计数
            if self.error_count > 50:
                return False

            return True
        except Exception:
            return False

    def is_network_healthy(self):
        """检查网络连接是否健康"""
        if self.mode != "network":
            return True

        # 如果没有网络连接，认为是正常状态（断网期间）
        if not self.network_reader or not self.network_writer:
            return True

        current_time = time.time()
        # 如果超过30秒没有收到网络数据，认为连接不健康
        if current_time - self.last_network_data_time > 30:
            return False

        # 如果网络错误过多，认为连接不健康
        if self.network_error_count > 10:
            return False

        return True

    def get_stats(self):
        """获取统计信息"""
        return {
            "read_count": self.read_count,
            "error_count": self.error_count,
            "rtcm_count": self.rtcm_count,
            "queue_size": self.data_queue.qsize(),
            "rtcm_queue_size": self.rtcm_queue.qsize() if self.rtcm_queue else 0,
            "last_gga_time": self.last_gga_time,
            "network_error_count": self.network_error_count,
            "last_network_data_time": self.last_network_data_time,
            "is_network_healthy": self.is_network_healthy(),
            "is_device_healthy": self.is_device_healthy(),
        }

    def diagnose_serial_port(self):
        """诊断串口状态"""
        if not self.device_port:
            return {"status": "no_port", "message": "无串口连接"}

        try:
            port_info = {
                "port": self.device_port.port,
                "baudrate": self.device_port.baudrate,
                "is_open": self.device_port.is_open,
                "timeout": self.device_port.timeout,
                "write_timeout": self.device_port.write_timeout,
            }

            if hasattr(self.device_port, "in_waiting"):
                port_info["in_waiting"] = self.device_port.in_waiting
            if hasattr(self.device_port, "out_waiting"):
                port_info["out_waiting"] = self.device_port.out_waiting

            # 检查是否有数据等待
            if (
                hasattr(self.device_port, "in_waiting")
                and self.device_port.in_waiting > 0
            ):
                port_info["has_data"] = True
                port_info["waiting_bytes"] = self.device_port.in_waiting
            else:
                port_info["has_data"] = False
                port_info["waiting_bytes"] = 0

            return {"status": "ok", "port_info": port_info}

        except Exception as e:
            return {"status": "error", "message": f"串口诊断失败: {e}"}


class DataCollectProcess(Process):
    def __init__(self, pipe, queue, reverse_queue):
        super(DataCollectProcess, self).__init__()
        self.name = "data_collect_service"
        self.queue = queue
        self.aqueue = asyncio.Queue(maxsize=100)
        self.reverse_queue = reverse_queue
        self.areverse_queue = asyncio.Queue(maxsize=100)
        self.pipe = pipe
        self.memory_monitor = MemoryMonitor(1024)  # 1GB限制

    def monitoring(self):
        """监控线程"""
        while True:
            try:
                if not self.memory_monitor.check_memory():
                    logging.warning("进程内存使用过高")
                time.sleep(60)
            except Exception as e:
                logging.error(f"监控线程错误: {e}")
                time.sleep(60)

    def run(self):
        if os.name == "nt":
            try:
                import ctypes

                ctypes.windll.kernel32.SetPriorityClass(
                    ctypes.windll.kernel32.GetCurrentProcess(), 0x00000020
                )
            except:
                pass

        tasks = {}
        self.tasks = tasks

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        if hasattr(loop, "set_debug"):
            loop.set_debug(False)

        self.loop = loop

        # 启动监控线程
        monitor_thread = Thread(target=self.monitoring, daemon=True)
        monitor_thread.start()

        # 启动队列转换线程
        trans_task0 = Thread(target=self.transition_task_queue, daemon=True)
        trans_task0.start()

        trans_task1 = Thread(target=self.transition_result_queue, daemon=True)
        trans_task1.start()

        detect_thread = Thread(target=self.detect_alive, daemon=True)
        detect_thread.start()

        # 启动主任务
        main_task = loop.create_task(
            manager_task(self.aqueue, self.areverse_queue, tasks)
        )
        self.main_task = main_task

        def callback(future):
            logging.debug(f"任务结束状态: {future.done()}")
            if future.exception():
                logging.error(f"任务异常: {future.exception()}")

        main_task.add_done_callback(callback)

        try:
            loop.run_forever()
        except KeyboardInterrupt:
            logging.info("收到中断信号，正在退出...")
        finally:
            # 快速清理所有任务
            for task_id in list(tasks.keys()):
                try:
                    task_info = tasks[task_id]
                    handles = task_info.get("handles", {})
                    if "hp_reader" in handles:
                        handles["hp_reader"].stop()
                except:
                    pass
            loop.close()
            logging.info("进程已结束")

    def transition_task_queue(self):
        """任务队列转换"""
        parent = psutil.Process(os.getppid())
        while parent.is_running():
            try:
                mes = self.queue.get(timeout=1)
                if self.aqueue.full():
                    try:
                        self.aqueue.get_nowait()
                    except:
                        pass
                self.aqueue.put_nowait(mes)
            except Exception as e:
                if e == "":
                    print(f"错误：{e}")
                time.sleep(0.1)

    def transition_result_queue(self):
        """结果队列转换"""
        parent = psutil.Process(os.getppid())
        while parent.is_running():
            try:
                if not self.areverse_queue.empty():
                    mes = self.areverse_queue.get_nowait()
                    self.reverse_queue.put(mes, timeout=1)
                else:
                    time.sleep(0.1)
            except Exception as e:
                if "timeout" not in str(e).lower():
                    logging.debug(f"结果队列转换: {e}")
                time.sleep(0.1)

    def detect_alive(self):
        parent = psutil.Process(os.getppid())
        while parent.is_running():
            time.sleep(5)


async def close_task(tasks, task, reverse_queue):
    """快速关闭任务"""
    task_id = task.get("id")
    if task_id not in tasks:
        return

    task_info = tasks[task_id]
    handles = task_info.get("handles", {})

    try:
        # 设置取消事件
        if "cancel_event" in handles:
            handles["cancel_event"].set()

        # 停止高性能读取器
        if "hp_reader" in handles:
            handles["hp_reader"].stop()

        # 快速取消所有任务
        cancel_tasks = []
        for task_name, task_obj in list(task_info.items()):
            if task_name != "handles" and hasattr(task_obj, "cancel"):
                task_obj.cancel()
                cancel_tasks.append(task_obj)

        # 等待任务取消，但设置较短的超时时间
        if cancel_tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*cancel_tasks, return_exceptions=True), timeout=1.0
                )
            except asyncio.TimeoutError:
                logging.warning(f"任务 {task_id} 取消超时")

        # 清理资源
        if task_id in device_priorities:
            del device_priorities[task_id]
        del tasks[task_id]

        await reverse_queue.put(
            {
                "_id": task_id,
                "id": task_id,
                "service": False,
                "run": False,
            }
        )

    except Exception as e:
        logging.error(f"停止任务失败: {e}")
    finally:
        gc.collect()


async def manager_task(queue, reverse_queue, tasks):
    """管理任务 - 支持并行启动"""
    localdate = datetime.date.today().strftime("%Y%m%d")
    memory_monitor = MemoryMonitor(800)
    memory_check_counter = 0

    # 待启动任务列表
    pending_tasks = []

    while True:
        try:
            memory_check_counter += 1
            # 减少管理器内存检查频率，避免过度检查影响性能
            if memory_check_counter % 10000 == 0:
                if not memory_monitor.check_memory():
                    logging.warning("管理器内存使用过高")

            # 处理并行启动的任务
            if pending_tasks:
                # 同时启动所有待启动任务
                for task_config in pending_tasks:
                    try:
                        task_id = task_config.get("id")
                        if task_id not in tasks:
                            tasks[task_id] = {
                                "main": asyncio.create_task(
                                    rtcm_device_client(
                                        config=task_config,
                                        reverse_queue=reverse_queue,
                                        tasks=tasks,
                                    )
                                )
                            }
                            logging.info(f"并行启动任务: {task_id}")
                    except Exception as e:
                        logging.error(f"启动任务失败: {e}")

                pending_tasks.clear()

                # 等待一小段时间让任务启动
                await asyncio.sleep(0.1)
                continue

            if queue.qsize() == 0:
                await asyncio.sleep(0.05)
                continue

            task = await asyncio.wait_for(queue.get(), timeout=1.0)

        except asyncio.TimeoutError:
            continue
        except Exception as e:
            logging.error(f"管理任务错误: {e}")
            await asyncio.sleep(0.1)
            continue

        try:
            if task.get("run") == "stop":
                if not tasks:
                    await reverse_queue.put(
                        {"msg": "没有正在运行的任务", "service": False, "run": False}
                    )
                elif tasks.get(task.get("id")):
                    await close_task(tasks, task, reverse_queue)
                continue
            elif task.get("run") == "update" and tasks.get(task.get("id")):
                await close_task(tasks, task, reverse_queue)
                await asyncio.sleep(0.1)
                # 加入待启动列表
                task["localdate"] = localdate
                if not os.path.exists(os.path.join(task["path"], "TestData")):
                    os.makedirs(os.path.join(task["path"], "TestData"))
                pending_tasks.append(task)
            elif task.get("run") == "update":
                continue

            # 处理新任务
            task["localdate"] = localdate
            if not os.path.exists(os.path.join(task["path"], "TestData")):
                os.makedirs(os.path.join(task["path"], "TestData"))
            if tasks.get(task.get("id")):
                continue

            # 加入待启动列表而不是立即启动
            pending_tasks.append(task)

        except Exception as e:
            logging.error(f"处理任务失败: {e}")


class GgaFileSource:
    def __init__(self, filename):
        self.filename = filename
        self._file_open = False
        self.file = None

    async def readline(self):
        if not self._file_open:
            try:
                self.file = await aiofiles.open(self.filename, "rb")
                self._file_open = True
            except Exception as e:
                logging.error(f"打开GGA文件失败: {e}")
                return b""

        try:
            line = await self.file.readline()
            if not line:
                await self.file.seek(0)
                line = await self.file.readline()
            return line
        except Exception as e:
            logging.error(f"读取GGA文件错误: {e}")
            return b""

    async def close(self):
        if self.file:
            try:
                await self.file.close()
                self._file_open = False
            except:
                pass


async def login_caster(config, s_writer, s_reader):
    if config.get("connect_method") == "网络":
        ntriplogin_row = gen_ntriplogin(
            config["mountpoint"], config["username"], config["password"]
        )
        try:
            s_writer.write(ntriplogin_row.encode())
            await asyncio.wait_for(s_writer.drain(), timeout=10.0)
            message = await asyncio.wait_for(s_reader.read(1024), timeout=10.0)
            if b"ICY 200" in message:
                return None
            else:
                return f"账号或密码错误/{message}/{config['username']},{config['password']}"
        except asyncio.TimeoutError:
            return "登录超时，服务器无响应"
    return None


async def rtcm_device_client(config, reverse_queue, tasks):
    """设备客户端主函数 - 统一使用高性能读取器，支持网络监控"""
    # 构造文件名
    if config.get("connect_method") == "串口":
        filename = (
            config.get("localdate")
            + "_"
            + "-".join(
                (
                    config.get("device_name"),
                    "SERIAL_MODE",
                    config.get("device_serial", ""),
                )
            )
        )
    else:
        filename = (
            config.get("localdate")
            + "_"
            + "-".join(
                (
                    config.get("device_name"),
                    config.get("server_name"),
                    config.get("mountpoint"),
                    config.get("device_serial", ""),
                )
            )
        )

    filename = os.path.join(config["path"], "TestData", filename)
    handles = {}
    logger = ReacordLog(filename)
    logger.values["_id"] = config["id"]

    # 获取设备配置
    device_config = device_configs.get(
        config.get("device_name"), device_configs["default"]
    )
    logging.info(f"设备 {config.get('device_name')} 使用统一高性能配置")

    # 设置设备优先级
    device_id = config.get("id")
    if device_id not in device_priorities:
        device_priorities[device_id] = {
            "last_active": time.time(),
            "weight": 1.0,
        }

    # 创建取消事件
    cancel_event = asyncio.Event()
    memory_monitor = MemoryMonitor(device_config.get("max_memory_mb", 800))

    # 创建网络监控器（仅网络模式）
    network_monitor = None
    if config.get("connect_method") == "网络":
        network_monitor = NetworkMonitor(config)
        handles["network_monitor"] = network_monitor

    # 获取当前事件循环
    main_loop = asyncio.get_event_loop()

    # 创建统一高性能读取器
    mode = "serial" if config.get("connect_method") == "串口" else "network"
    hp_reader = UnifiedHighPerformanceReader(device_config, logger, mode)
    handles["hp_reader"] = hp_reader

    # 创建GGA文件源
    if config.get("connect_method") == "网络" and config.get("gga_source") != "com":
        handles["gga_file_source"] = GgaFileSource(config.get("gfile"))

    # 创建处理任务
    task_list = []
    if config.get("connect_method") == "串口":
        task_list.append(("data_processor", unified_data_processor))
    else:
        task_list.extend(
            [
                ("data_processor", unified_data_processor),
                ("rtcm_processor", unified_rtcm_processor),
                ("gga_sender", unified_gga_sender),
            ]
        )

    # 并行创建所有任务
    for task_name, task_func in task_list:
        tasks[config["id"]][task_name] = asyncio.create_task(
            task_func(
                config,
                handles,
                filename,
                logger,
                reverse_queue,
                device_config,
                cancel_event,
                memory_monitor,
            )
        )

    handles["cancel_event"] = cancel_event
    tasks[config["id"]]["handles"] = handles
    await reverse_queue.put(config)

    # 连接管理循环
    last_network_check = time.time()
    network_retry_interval = 1.0  # 减少初始重试间隔，加快首次连接
    last_status_update = time.time()
    status_update_interval = 0.2  # 增加状态更新频率，让用户更快看到状态变化
    network_health_check_interval = 10.0  # 减少网络健康检查间隔，更快响应
    last_network_health_check = time.time()
    network_disconnected = False
    memory_check_counter = 0

    try:
        while not cancel_event.is_set():
            try:
                memory_check_counter += 1
                # 减少内存检查频率，避免过度检查影响网络处理性能
                if memory_check_counter % 50000 == 0:
                    if not memory_monitor.check_memory():
                        logger.logger.warning("内存使用过高")

                current_time = time.time()

                # 网络健康检查
                if config.get("connect_method") == "网络" and network_monitor:
                    if (
                        current_time - last_network_health_check
                        > network_health_check_interval
                    ):
                        last_network_health_check = current_time
                        network_available = (
                            await network_monitor.check_network_connectivity()
                        )

                        if not network_available and not network_disconnected:
                            # 网络断开，清理网络连接并停止网络通信
                            logger.logger.warning("检测到网络断开，停止网络通信")
                            network_disconnected = True

                            # 彻底清理网络连接
                            if handles.get("hp_reader"):
                                handles["hp_reader"]._cleanup_network_connection()
                            handles["network_reader"] = None
                            handles["network_writer"] = None
                            logger.values["service"] = False
                            logger.values["msg"] = "网络连接断开，设备数据继续采集"
                            logger.values["network_status"] = "断开"

                            # 立即发送断网通知
                            try:
                                await reverse_queue.put(logger.values.copy())
                            except Exception as e:
                                logging.debug(f"断网通知发送失败: {e}")

                        elif network_available and network_disconnected:
                            # 网络恢复，准备重新连接
                            logger.logger.info("检测到网络恢复，准备重新连接差分服务器")
                            network_disconnected = False
                            network_retry_interval = 1.0  # 重置重试间隔
                            logger.values["msg"] = (
                                "网络连接已恢复，正在重新连接差分服务器"
                            )
                            logger.values["network_status"] = "恢复中"

                            # 立即发送恢复通知
                            try:
                                await reverse_queue.put(logger.values.copy())
                            except Exception as e:
                                logging.debug(f"恢复通知发送失败: {e}")

                            # 强制重新连接差分服务器
                            last_network_check = 0  # 立即尝试重连

                # 串口连接管理
                if handles.get("device_port") is None:
                    try:
                        import serial

                        logger.logger.info(
                            f"正在连接串口: {config.get('device_serial')}, 波特率: {config.get('baudrate')}"
                        )

                        serial_port = serial.Serial(
                            port=config.get("device_serial"),
                            baudrate=int(config.get("baudrate")),
                            timeout=0.1,  # 增加超时时间
                            write_timeout=0.1,  # 增加写超时
                            parity=serial.PARITY_NONE,
                            stopbits=serial.STOPBITS_ONE,
                            bytesize=serial.EIGHTBITS,
                        )

                        # 设置更大的缓冲区
                        if hasattr(serial_port, "set_buffer_size"):
                            serial_port.set_buffer_size(rx_size=32768, tx_size=16384)

                        # 清空缓冲区
                        serial_port.reset_input_buffer()
                        serial_port.reset_output_buffer()

                        handles["device_port"] = serial_port
                        logger.values["device"] = True
                        logger.logger.info(
                            f"设备串口 {config.get('device_serial')} 连接成功 (波特率: {config.get('baudrate')})"
                        )

                        # 检查串口状态
                        if hasattr(serial_port, "in_waiting"):
                            logger.logger.info(
                                f"串口输入缓冲区大小: {serial_port.in_waiting}"
                            )

                        # 启动高性能读取器
                        if config.get("connect_method") == "串口":
                            hp_reader.start_serial(serial_port)
                        else:
                            # 网络模式：启动设备读取，网络连接将在后续添加
                            hp_reader.start_network(serial_port, None, None, main_loop)

                    except Exception as e:
                        logger.logger.error(f"设备串口连接错误: {e}")
                        logger.values["device"] = False
                        logger.values["msg"] = f"设备串口连接错误: {e}"

                        # 添加更详细的错误信息
                        if "could not open port" in str(e).lower():
                            logger.values["msg"] += " - 串口可能被其他程序占用"
                        elif "access is denied" in str(e).lower():
                            logger.values["msg"] += " - 串口访问被拒绝，请检查权限"
                        elif "device not found" in str(e).lower():
                            logger.values["msg"] += " - 设备未找到，请检查连接"

                        await asyncio.sleep(3)

                # 网络连接管理
                if config.get("connect_method") == "网络" and not network_disconnected:
                    if (
                        handles.get("network_reader") is None
                        or handles.get("network_writer") is None
                    ) and current_time - last_network_check > network_retry_interval:
                        last_network_check = current_time
                        try:
                            # 在重连前彻底清理旧连接
                            if handles.get("hp_reader"):
                                handles["hp_reader"]._cleanup_network_connection()

                            logger.logger.info(
                                f"连接差分服务器 {config.get('server')}:{config.get('server_port')}..."
                            )
                            s_reader, s_writer = await asyncio.wait_for(
                                asyncio.open_connection(
                                    config.get("server"), int(config.get("server_port"))
                                ),
                                timeout=10.0,
                            )
                            msg = await login_caster(config, s_writer, s_reader)
                            if msg is not None:
                                raise Exception(msg)

                            handles["network_reader"] = s_reader
                            handles["network_writer"] = s_writer
                            logger.values["service"] = True
                            logger.values["network_status"] = "已连接"
                            logger.logger.info("差分服务器连接成功")
                            network_retry_interval = 1.0

                            # 更新高性能读取器的网络连接
                            if (
                                handles.get("hp_reader")
                                and handles["hp_reader"].running
                            ):
                                handles["hp_reader"].network_reader = s_reader
                                handles["hp_reader"].network_writer = s_writer
                                handles["hp_reader"].main_loop = main_loop
                                handles["hp_reader"].network_error_count = (
                                    0  # 重置错误计数
                                )
                                handles["hp_reader"].last_network_data_time = (
                                    time.time()
                                )

                                # 启动新的RTCM读取线程
                                rtcm_thread = Thread(
                                    target=handles["hp_reader"]._rtcm_read_thread,
                                    daemon=True,
                                )
                                rtcm_thread.start()
                                handles["hp_reader"].threads.append(rtcm_thread)
                                logger.logger.info("新RTCM读取线程已启动")

                        except Exception as e:
                            logger.values["service"] = False
                            logger.logger.error(f"差分服务连接失败: {e}")
                            logger.values["msg"] = f"差分服务连接失败: {e}"
                            logger.values["network_status"] = "连接失败"
                            # 确保清理失败的连接
                            if handles.get("hp_reader"):
                                handles["hp_reader"]._cleanup_network_connection()
                            handles["network_reader"] = None
                            handles["network_writer"] = None
                            network_retry_interval = min(
                                network_retry_interval * 1.2, 30.0
                            )

                            # 发送连接失败通知
                            try:
                                await reverse_queue.put(logger.values.copy())
                            except Exception as e:
                                logging.debug(f"连接失败通知发送失败: {e}")

                elif config.get("connect_method") == "网络" and network_disconnected:
                    # 网络断开状态下，定期更新状态
                    if current_time - last_status_update > 1.0:  # 每秒更新一次
                        logger.values["msg"] = "网络连接断开，等待网络恢复"
                        logger.values["network_status"] = "断开"
                        logger.values["service"] = False
                        try:
                            await reverse_queue.put(logger.values.copy())
                        except Exception as e:
                            logging.debug(f"断网状态更新失败: {e}")
                        last_status_update = current_time

                # 检查网络连接健康状态
                if config.get("connect_method") == "网络" and handles.get("hp_reader"):
                    if not handles["hp_reader"].is_network_healthy():
                        logger.logger.warning("网络连接不健康，重置网络连接")
                        # 彻底清理旧的网络连接
                        if handles.get("hp_reader"):
                            handles["hp_reader"]._cleanup_network_connection()
                        handles["network_reader"] = None
                        handles["network_writer"] = None
                        logger.values["service"] = False
                        logger.values["msg"] = "网络连接不健康，正在重新连接"
                        logger.values["network_status"] = "重连中"
                        last_network_check = 0  # 立即尝试重连

                # 任务监控 - 快速重启异常任务
                for task_name, task_func in task_list:
                    if tasks[config["id"]][task_name].done():
                        exception = tasks[config["id"]][task_name].exception()
                        if (
                            exception
                            and not isinstance(exception, asyncio.CancelledError)
                            and not cancel_event.is_set()
                        ):
                            logger.logger.error(f"{task_name}任务异常: {exception}")
                            tasks[config["id"]][task_name] = asyncio.create_task(
                                task_func(
                                    config,
                                    handles,
                                    filename,
                                    logger,
                                    reverse_queue,
                                    device_config,
                                    cancel_event,
                                    memory_monitor,
                                )
                            )
                            logger.logger.info(f"已重启{task_name}任务")

                # 定期检查串口状态和数据流
                if (
                    handles.get("device_port")
                    and current_time - last_status_update > 5.0
                ):
                    try:
                        # 诊断串口状态
                        if handles.get("hp_reader"):
                            diag_result = handles["hp_reader"].diagnose_serial_port()
                            if diag_result["status"] == "ok":
                                port_info = diag_result["port_info"]
                                logger.logger.debug(
                                    f"串口状态: 开放={port_info['is_open']}, 等待数据={port_info['waiting_bytes']}字节"
                                )

                                # 如果长时间没有数据，记录警告
                                if (
                                    port_info["waiting_bytes"] == 0
                                    and (current_time - last_status_update) > 10
                                ):
                                    logger.logger.warning(
                                        "串口长时间无数据，请检查设备是否正常输出"
                                    )
                            else:
                                logger.logger.error(
                                    f"串口诊断失败: {diag_result['message']}"
                                )
                    except Exception as e:
                        logger.logger.debug(f"串口状态检查错误: {e}")

                # 高频率状态更新
                if current_time - last_status_update > status_update_interval:
                    last_status_update = current_time
                    try:
                        # 获取统计信息
                        stats = hp_reader.get_stats()
                        logger.values.update(
                            {
                                "read_count": stats["read_count"],
                                "rtcm_count": stats["rtcm_count"],
                                "network_healthy": stats["is_network_healthy"],
                            }
                        )

                        # 添加网络状态信息
                        if network_monitor:
                            network_status = network_monitor.get_network_status()
                            logger.values.update(
                                {
                                    "network_available": network_status["is_available"],
                                    "network_failures": network_status[
                                        "consecutive_failures"
                                    ],
                                    "network_down_duration": network_status[
                                        "down_duration"
                                    ],
                                }
                            )

                        await reverse_queue.put(logger.values.copy())
                        if logger.values.get("msg"):
                            del logger.values["msg"]
                    except Exception as e:
                        logging.debug(f"状态更新失败: {e}")

                device_priorities[device_id]["last_active"] = current_time
                await asyncio.sleep(0.05)

            except asyncio.CancelledError:
                logger.logger.info("主循环被取消")
                break
            except Exception as e:
                logger.logger.error(f"主循环错误: {e}")
                await asyncio.sleep(0.5)

    except asyncio.CancelledError:
        logger.logger.info("rtcm_device_client被取消")
    finally:
        # 快速清理
        cancel_event.set()
        if "hp_reader" in handles:
            handles["hp_reader"].stop()
        if isinstance(handles.get("gga_file_source"), GgaFileSource):
            try:
                await handles["gga_file_source"].close()
            except:
                pass
        gc.collect()
        logger.logger.info("rtcm_device_client已退出")


async def unified_data_processor(
    config,
    handles,
    filename,
    logger,
    reverse_queue,
    device_config,
    cancel_event,
    memory_monitor,
):
    """统一的数据处理器 - 处理设备数据并解析GGA"""
    num = 0
    buffer = bytearray()
    last_write_time = time.time()
    file_handle = None
    hp_reader = handles.get("hp_reader")
    last_status_update = time.time()
    memory_check_counter = 0
    gga_process_counter = 0
    last_gga_data = None

    logger.logger.info("统一数据处理器已启动")

    # 初始化状态为等待数据
    logger.values.update(
        {
            "age": "",
            "nsat": "0",
            "state": "等待数据",
            "signal_status": "正常",
            "in_tunnel": False,
        }
    )

    try:
        file_handle = await aiofiles.open(filename + "-W.txt", "ab")

        while not cancel_event.is_set():
            try:
                memory_check_counter += 1
                # 进一步减少内存检查频率，避免频繁打断数据处理
                if memory_check_counter % 200000 == 0:
                    if not memory_monitor.check_memory():
                        logger.logger.warning("数据处理器内存使用过高")

                # 获取设备数据
                data = await hp_reader.get_device_data(timeout=0.2)
                if not data:
                    # 定期写入缓冲区
                    current_time = time.time()
                    if (
                        buffer
                        and current_time - last_write_time
                        > device_config["write_delay"]
                    ):
                        await file_handle.write(buffer)
                        await file_handle.flush()
                        buffer.clear()
                        last_write_time = current_time

                    # 网络模式下检查网络状态，确保UI更新
                    if config.get("connect_method") == "网络":
                        current_time = time.time()
                        if current_time - last_status_update > 0.5:
                            last_status_update = current_time
                            try:
                                await reverse_queue.put(logger.values.copy())
                            except Exception as e:
                                logging.debug(f"状态更新失败: {e}")
                    continue

                # 收到数据，开始处理

                num += len(data)
                logger.values["recv"] = num

                # 解析GGA数据
                try:
                    ggas = gga_ewc.findall(data)
                    if ggas:
                        gga_process_counter += 1
                        # 处理最后一个GGA
                        gga = ggas[-1]
                        gga_parts = gga.split(b",")
                        last_gga_data = gga

                        if len(gga_parts) >= 8:
                            try:
                                # 解析卫星数 (索引7)
                                nsat_value = (
                                    gga_parts[7].decode("utf-8").strip()
                                    if gga_parts[7]
                                    else "0"
                                )

                                # 检查是否有有效的卫星数据
                                nsat_int = (
                                    int(nsat_value) if nsat_value.isdigit() else 0
                                )

                                # 解析定位状态 (索引6)
                                state_code = (
                                    gga_parts[6].decode("utf-8").strip()
                                    if gga_parts[6]
                                    else "0"
                                )

                                # 检查定位状态和卫星数，判断是否异常
                                if (
                                    nsat_int == 0
                                    or state_code == "0"
                                    or not state_code.isdigit()
                                ):
                                    # 天线断开或信号异常的情况（如进入隧道）
                                    if nsat_int == 0:
                                        state_value = (
                                            "无卫星信号"  # 更具体地表示隧道等场景
                                        )
                                    else:
                                        state_value = "信号异常"
                                    age_value = ""  # 龄期显示为空
                                    nsat_value = "0"

                                    # 记录信号丢失时间，用于统计
                                    if not hasattr(logger, "signal_lost_time"):
                                        logger.signal_lost_time = time.time()
                                else:
                                    # 恢复信号时重置丢失时间
                                    if hasattr(logger, "signal_lost_time"):
                                        signal_lost_duration = (
                                            time.time() - logger.signal_lost_time
                                        )
                                        if (
                                            signal_lost_duration > 5
                                        ):  # 超过5秒的信号丢失记录到日志
                                            logger.logger.info(
                                                f"卫星信号恢复，信号丢失持续时间: {signal_lost_duration:.1f}秒"
                                            )
                                        delattr(logger, "signal_lost_time")

                                    state_value = (
                                        STATE_D.get(int(state_code))
                                        if state_code.isdigit()
                                        else "未知"
                                    )

                                    # 解析差分龄期 (索引13) - 串口模式下应该为空
                                    age_value = ""
                                    if (
                                        config.get("connect_method") == "网络"
                                        and len(gga_parts) > 13
                                        and gga_parts[13]
                                    ):
                                        age_str = gga_parts[13].decode("utf-8").strip()
                                        if age_str and age_str != "":
                                            try:
                                                age_value = f"{float(age_str):.1f}"
                                            except:
                                                age_value = age_str

                                # 更新logger值
                                logger.values.update(
                                    {
                                        "age": age_value,
                                        "nsat": nsat_value,
                                        "state": state_value,
                                        "id": uuid.uuid4().hex,
                                        "device": True,
                                        "gga_count": gga_process_counter,
                                        "signal_status": (
                                            "异常" if nsat_int == 0 else "正常"
                                        ),
                                        "in_tunnel": nsat_int
                                        == 0,  # 标记是否在隧道等无信号环境
                                        "signal_lost_duration": (
                                            time.time() - logger.signal_lost_time
                                            if hasattr(logger, "signal_lost_time")
                                            else 0
                                        ),
                                    }
                                )

                                # 网络模式下发送GGA（即使是异常数据也要发送）
                                if config.get("connect_method") == "网络":
                                    await hp_reader.send_gga(gga + b"\r\n")

                            except Exception as e:
                                logging.error(f"GGA解析错误: {e}")
                                # 解析失败时，也设置为异常状态
                                logger.values.update(
                                    {
                                        "age": "",
                                        "nsat": "0",
                                        "state": "数据异常",
                                        "id": uuid.uuid4().hex,
                                        "device": True,
                                        "gga_count": gga_process_counter,
                                        "signal_status": "异常",
                                    }
                                )
                    else:
                        # 没有找到GGA数据，但有其他数据流，保持正常采集
                        if (
                            gga_process_counter % 100 == 0
                        ):  # 每100次循环更新一次，避免过于频繁
                            logger.values.update(
                                {
                                    "age": "",
                                    "nsat": "0",
                                    "state": "数据采集中",  # 表示正在采集但没有GGA
                                    "signal_status": "正常",  # 有数据流就是正常
                                    "in_tunnel": False,
                                }
                            )

                except Exception as e:
                    logging.error(f"GGA处理错误: {e}")
                    # 处理失败时，保持正常采集状态
                    logger.values.update(
                        {
                            "age": "",
                            "nsat": "0",
                            "state": "数据采集中",
                            "signal_status": "正常",
                            "in_tunnel": False,
                        }
                    )

                # 缓冲数据
                buffer.extend(data)

                # 控制缓冲区大小
                if len(buffer) >= device_config["buffer_size"]:
                    await file_handle.write(buffer)
                    await file_handle.flush()
                    buffer.clear()
                    last_write_time = time.time()

                # 高频率状态更新
                current_time = time.time()
                if current_time - last_status_update > 0.5:  # 每0.5秒更新一次
                    last_status_update = current_time
                    try:
                        await reverse_queue.put(logger.values.copy())
                    except Exception as e:
                        logging.debug(f"状态更新失败: {e}")

                # 减少日志频率
                if num % 500000 == 0:
                    logger.logger.info(
                        f"数据处理统计: {num} 字节, GGA处理: {gga_process_counter}"
                    )

            except asyncio.CancelledError:
                logger.logger.info("数据处理循环被取消")
                break
            except Exception as e:
                logger.logger.error(f"数据处理错误: {e}")
                await asyncio.sleep(0.01)

    except asyncio.CancelledError:
        logger.logger.info("统一数据处理器被取消")
    except Exception as e:
        logger.logger.error(f"数据处理文件错误: {e}")
    finally:
        if file_handle:
            if buffer:
                try:
                    await file_handle.write(buffer)
                    await file_handle.flush()
                except:
                    pass
            await file_handle.close()
        buffer.clear()
        gc.collect()
        logger.logger.info("统一数据处理器已关闭")


async def unified_rtcm_processor(
    config,
    handles,
    filename,
    logger,
    reverse_queue,
    device_config,
    cancel_event,
    memory_monitor,
):
    """统一的RTCM处理器 - 处理RTCM数据"""
    num = 0
    buffer = bytearray()
    file_handle = None
    last_write_time = time.time()
    hp_reader = handles.get("hp_reader")
    memory_check_counter = 0

    logger.logger.info("统一RTCM处理器已启动")

    try:
        file_handle = await aiofiles.open(filename + "-VRS.download", "ab")

        while not cancel_event.is_set():
            try:
                memory_check_counter += 1
                # 进一步减少内存检查频率，避免频繁打断RTCM处理
                if memory_check_counter % 200000 == 0:
                    if not memory_monitor.check_memory():
                        logger.logger.warning("RTCM处理器内存使用过高")

                # 获取RTCM数据
                data = await hp_reader.get_rtcm_data(timeout=0.2)
                if not data:
                    # 定期写入缓冲区
                    current_time = time.time()
                    if (
                        buffer
                        and current_time - last_write_time
                        > device_config["write_delay"]
                    ):
                        await file_handle.write(buffer)
                        await file_handle.flush()
                        buffer.clear()
                        last_write_time = current_time
                    continue

                num += len(data)
                logger.values["rtcm"] = num

                buffer.extend(data)

                # 控制缓冲区大小
                if len(buffer) >= device_config["buffer_size"]:
                    await file_handle.write(buffer)
                    await file_handle.flush()
                    buffer.clear()
                    last_write_time = time.time()

                # 减少日志频率
                if num % 500000 == 0:
                    logger.logger.info(f"RTCM处理统计: {num} 字节")

            except asyncio.CancelledError:
                logger.logger.info("RTCM处理循环被取消")
                break
            except Exception as e:
                logger.logger.error(f"RTCM处理错误: {e}")
                await asyncio.sleep(0.01)

    except asyncio.CancelledError:
        logger.logger.info("统一RTCM处理器被取消")
    finally:
        if file_handle:
            if buffer:
                try:
                    await file_handle.write(buffer)
                    await file_handle.flush()
                except:
                    pass
            await file_handle.close()
        buffer.clear()
        gc.collect()
        logger.logger.info("统一RTCM处理器已关闭")


async def unified_gga_sender(
    config,
    handles,
    filename,
    logger,
    reverse_queue,
    device_config,
    cancel_event,
    memory_monitor,
):
    """统一的GGA发送器 - 从文件发送GGA，支持网络断开检测"""
    if config.get("gga_source") == "com":
        # 如果GGA来源是串口，数据处理器已经处理了
        return

    num = 0
    memory_check_counter = 0
    gga_file_source = handles.get("gga_file_source")
    hp_reader = handles.get("hp_reader")
    network_monitor = handles.get("network_monitor")
    consecutive_failures = 0
    max_consecutive_failures = 5
    logger.logger.info("统一GGA发送器已启动")

    try:
        while not cancel_event.is_set():
            try:
                memory_check_counter += 1
                # 进一步减少内存检查频率，避免频繁打断GGA发送
                if memory_check_counter % 200000 == 0:
                    if not memory_monitor.check_memory():
                        logger.logger.warning("GGA发送器内存使用过高")

                # 检查网络状态
                if network_monitor and not network_monitor.is_network_available:
                    logger.logger.info("网络不可用，GGA发送器等待网络恢复")
                    await network_monitor.wait_for_network_recovery()
                    consecutive_failures = 0
                    continue

                if not gga_file_source:
                    await asyncio.sleep(0.1)
                    continue

                # 从文件读取GGA
                line = await gga_file_source.readline()
                if line:
                    num += len(line)
                    logger.values["gga_sent"] = num

                    # 发送GGA
                    success = await hp_reader.send_gga(line)
                    if success:
                        consecutive_failures = 0
                    else:
                        consecutive_failures += 1
                        if consecutive_failures >= max_consecutive_failures:
                            logger.logger.warning(
                                f"GGA发送连续失败 {consecutive_failures} 次"
                            )
                            consecutive_failures = 0
                    # 控制发送频率
                    await asyncio.sleep(0.1)  # 每100ms发送一次
                else:
                    await asyncio.sleep(0.1)

            except asyncio.CancelledError:
                logger.logger.info("GGA发送循环被取消")
                break
            except Exception as e:
                logger.logger.error(f"GGA发送错误: {e}")
                consecutive_failures += 1
                await asyncio.sleep(0.1)

    except asyncio.CancelledError:
        logger.logger.info("统一GGA发送器被取消")
    finally:
        logger.logger.info("统一GGA发送器已关闭")
