import tkinter as tk
from tkinter import ttk
import time
import random

i2c_controller_is_ft4222 = True

if i2c_controller_is_ft4222:
    from ftdi4222.pyftdi4222 import I2cController
    import ft4222
    import ft4222.I2CMaster


def format_hex(data, sep=" "):
    """格式化十六进制数据"""
    if isinstance(data, (list, tuple, bytes)):
        return sep.join(f"{b:02X}" for b in data)
    return f"{data:02X}"


class T22I2CExecutor:
    def __init__(self):
        self.i2c_master = None
        self.i2c_slave = None
        self.i2c_slave_addr = 0x60
        self.com_type = "i2c"
        self.verbose = True  # 控制是否打印 I2C 通信日志
        self._configured = False  # 标记是否已配置设备

    def _log_verbose(self, msg):
        """输出 verbose 日志到终端"""
        if self.verbose:
            print(msg)

    def open_master(self, addr='FT4222 A', speed=400):
        if not self._configured:
            self.i2c_master = I2cController()
            self.i2c_master.configure(addr)
            self._configured = True
        # 设置I2C速率
        self.i2c_master._ftdi4222.i2cMaster_Init(speed)
        if self.verbose:
            self._log_verbose(f"Open master: {addr}, Speed: {speed}K")

    def open_slave(self, slave_addr=0x60):
        self.i2c_slave_addr = slave_addr
        self.i2c_slave = self.i2c_master.get_port(slave_addr)
        if self.verbose:
            self._log_verbose(f"Open slave: 0x{slave_addr:02X}")

    def close_slave(self):
        self.i2c_slave = None
        if self.verbose:
            self._log_verbose("Slave closed")

    def close_master(self):
        self.i2c_slave = None
        # 不清空 i2c_master，保持设备句柄以便复用

    def write_packet(self, data):
        self._log_verbose(f"> ADDR: 0x{self.i2c_slave_addr:02X} Data: {format_hex(data)}")
        if self.com_type == "i2c" and self.i2c_slave:
            if isinstance(data, list):
                data = bytes(data)
            self.i2c_slave.write(data)

    def step_write_start(self, data):
        """
        发送 START + 设备地址 + 数据字节
        i2cMaster_WriteEx 会自动发送 (slave_addr << 1) + RW 作为第一个字节
        """
        if self.verbose:
            self._log_verbose(f"[STEP START] ADDR: 0x{self.i2c_slave_addr:02X} (Write)")
            self._log_verbose(f"[STEP START] Data: {format_hex(data)}")
        if self.com_type == "i2c" and self.i2c_master:
            # 第一个数据字节
            combined = list(data)
            self.i2c_master._ftdi4222.i2cMaster_WriteEx(
                self.i2c_slave_addr,
                ft4222.I2CMaster.Flag.START,
                bytes(combined)
            )
            return True
        return False

    def step_write_data(self, byte):
        """
        发送单个数据字节 (不带 START/STOP)
        用于单步调试的中间步骤
        """
        if self.verbose:
            self._log_verbose(f"[STEP DATA] 0x{byte:02X}")
        if self.com_type == "i2c" and self.i2c_master:
            # 使用 Flag.NONE 发送数据，不产生 START
            self.i2c_master._ftdi4222.i2cMaster_WriteEx(
                self.i2c_slave_addr,
                ft4222.I2CMaster.Flag.NONE,
                bytes([byte])
            )
            return True
        return False

    def step_write_stop(self):
        """
        发送 STOP condition
        用于结束单步调试
        """
        if self.verbose:
            self._log_verbose("[STEP STOP]")
        if self.com_type == "i2c" and self.i2c_master:
            # 发送一个 dummy 字节带 STOP flag
            # 或者直接用读操作带 STOP flag
            self.i2c_master._ftdi4222.i2cMaster_ReadEx(
                self.i2c_slave_addr,
                ft4222.I2CMaster.Flag.STOP,
                0  # 读取0字节，但会产生 STOP
            )
            return True
        return False

    def read_packet(self, length):
        if self.com_type == "i2c" and self.i2c_slave:
            response_data = self.i2c_slave.read(length)
            self._log_verbose(f"< Response: {format_hex(response_data)}")
            return response_data
        return None

    def execute_wr(self, reg_addr_bytes, data_bytes):
        """
        执行写操作: WR 15 00 00 04 11 22 33 44
        reg_addr_bytes: [0x15, 0x00, 0x00] - 寄存器地址
        data_bytes: [0x04, 0x11, 0x22, 0x33, 0x44] - 写入长度(04) + 数据(11 22 33 44)
        """
        write_data = reg_addr_bytes + data_bytes
        self.write_packet(write_data)
        # time.sleep(0.01)
        return True

    def execute_rd(self, reg_addr_bytes, length_byte):
        """
        执行读操作: RD 15 00 00 04
        需要发送写帧和读帧：
        - 写帧: 寄存器地址 + 长度字节
        - 读帧: 读取指定字节的数据
        """
        # 构造写帧
        length_val = length_byte[0]

        # 发送写帧: 寄存器地址 + 长度
        write_frame = reg_addr_bytes + [length_val]
        self.write_packet(write_frame)

        # 读取数据
        read_data = self.read_packet(length_val)

        return read_data


class T22RunnerApp:
    def __init__(self, root):
        self.root = root
        root.title("T22 I2C Runner")

        # 创建菜单栏
        self.create_menu_bar()

        # 创建主 Frame
        main_frame = ttk.Frame(root)
        main_frame.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

        # ========== 1. Device Control (放在最顶端) ==========
        control_frame = ttk.LabelFrame(main_frame, text="Device Control")
        control_frame.pack(pady=5, fill=tk.X)

        # 打开设备按钮
        self.open_button = ttk.Button(control_frame, text="Open Device", command=self.open_device)
        self.open_button.pack(side=tk.LEFT, padx=5, pady=5)

        # I2C 从机地址
        ttk.Label(control_frame, text="Slave Addr:").pack(side=tk.LEFT, padx=5)
        self.slave_addr_var = tk.StringVar(value="60")
        self.slave_addr_entry = ttk.Entry(control_frame, textvariable=self.slave_addr_var, width=6)
        self.slave_addr_entry.pack(side=tk.LEFT, padx=5)

        # I2C 通信日志开关
        self.verbose_var = tk.BooleanVar(value=True)
        self.verbose_check = ttk.Checkbutton(control_frame, text="I2C Log", variable=self.verbose_var,
                                            command=self.toggle_verbose)
        self.verbose_check.pack(side=tk.LEFT, padx=10)

        # I2C 速率设置
        ttk.Label(control_frame, text="I2C Speed:").pack(side=tk.LEFT, padx=5)
        self.i2c_speed_var = tk.StringVar(value="400K")
        self.i2c_speed_combo = ttk.Combobox(control_frame, textvariable=self.i2c_speed_var,
                                            values=["100K", "400K", "1M"], width=5, state="readonly")
        self.i2c_speed_combo.pack(side=tk.LEFT, padx=5)

        # ========== 2. Command Input ==========
        input_frame = ttk.LabelFrame(main_frame, text="Command Input")
        input_frame.pack(pady=5, fill=tk.X)

        # 命令输入框
        ttk.Label(input_frame, text="Command:").pack(side=tk.LEFT, padx=5, pady=5)
        self.command_entry = ttk.Entry(input_frame, width=50)
        self.command_entry.pack(side=tk.LEFT, padx=5, pady=5)
        self.command_entry.bind("<Return>", lambda e: self.execute_command())

        # 执行按钮
        self.execute_button = ttk.Button(input_frame, text="Execute", command=self.execute_command)
        self.execute_button.pack(side=tk.LEFT, padx=5, pady=5)

        # 清除按钮
        self.clear_button = ttk.Button(input_frame, text="Clear Log", command=self.clear_log)
        self.clear_button.pack(side=tk.LEFT, padx=5, pady=5)

        # 创建随机测试区域 Frame
        test_frame = ttk.LabelFrame(main_frame, text="Random Read/Write Test (RAND_TEST)")
        test_frame.pack(pady=5, fill=tk.X)

        # 测试参数输入
        param_frame = ttk.Frame(test_frame)
        param_frame.pack(pady=5, fill=tk.X)

        # 起始地址
        ttk.Label(param_frame, text="Start Addr (hex):").pack(side=tk.LEFT, padx=2)
        self.start_addr_var = tk.StringVar(value="15fd00")
        self.start_addr_entry = ttk.Entry(param_frame, textvariable=self.start_addr_var, width=10)
        self.start_addr_entry.pack(side=tk.LEFT, padx=5)

        # 最大字节长度
        ttk.Label(param_frame, text="Max Length:").pack(side=tk.LEFT, padx=2)
        self.max_len_var = tk.StringVar(value="4")
        self.max_len_entry = ttk.Entry(param_frame, textvariable=self.max_len_var, width=5)
        self.max_len_entry.pack(side=tk.LEFT, padx=5)

        # 测试次数
        ttk.Label(param_frame, text="Test Count:").pack(side=tk.LEFT, padx=2)
        self.test_count_var = tk.StringVar(value="100")
        self.test_count_entry = ttk.Entry(param_frame, textvariable=self.test_count_var, width=6)
        self.test_count_entry.pack(side=tk.LEFT, padx=5)

        # 随机长度选项
        self.random_len_var = tk.BooleanVar(value=False)
        self.random_len_check = ttk.Checkbutton(param_frame, text="Random Length", variable=self.random_len_var)
        self.random_len_check.pack(side=tk.LEFT, padx=5)

        # 测试按钮
        self.test_button = ttk.Button(param_frame, text="Start Test", command=self.start_random_test)
        self.test_button.pack(side=tk.LEFT, padx=10)

        # 停止按钮
        self.stop_button = ttk.Button(param_frame, text="Stop", command=self.stop_random_test)
        self.stop_button.pack(side=tk.LEFT, padx=5)

        # 创建调试模式区域 Frame
        debug_frame = ttk.LabelFrame(main_frame, text="Debug Mode (单步调试)")
        debug_frame.pack(pady=5, fill=tk.X)

        # 调试控制区
        debug_control_frame = ttk.Frame(debug_frame)
        debug_control_frame.pack(pady=5, fill=tk.X)

        # 调试模式开关
        self.debug_mode_var = tk.BooleanVar(value=False)
        self.debug_mode_check = ttk.Checkbutton(debug_control_frame, text="Enable Debug Mode",
                                                 variable=self.debug_mode_var,
                                                 command=self.toggle_debug_mode)
        self.debug_mode_check.pack(side=tk.LEFT, padx=5)

        # 单步执行按钮
        self.step_button = ttk.Button(debug_control_frame, text="Step (单步发送)",
                                       command=self.debug_step, state='disabled')
        self.step_button.pack(side=tk.LEFT, padx=5)

        # 全部发送按钮
        self.send_all_button = ttk.Button(debug_control_frame, text="Send All (发送全部)",
                                          command=self.debug_send_all, state='disabled')
        self.send_all_button.pack(side=tk.LEFT, padx=5)

        # 复位按钮
        self.reset_button = ttk.Button(debug_control_frame, text="Reset (复位)",
                                        command=self.debug_reset, state='disabled')
        self.reset_button.pack(side=tk.LEFT, padx=5)

        # 调试状态显示
        status_frame = ttk.Frame(debug_frame)
        status_frame.pack(pady=5, fill=tk.X)

        ttk.Label(status_frame, text="Current:").pack(side=tk.LEFT, padx=5)
        self.debug_current_label = ttk.Label(status_frame, text="--", foreground="blue")
        self.debug_current_label.pack(side=tk.LEFT, padx=5)

        ttk.Label(status_frame, text="Progress:").pack(side=tk.LEFT, padx=5)
        self.debug_progress_label = ttk.Label(status_frame, text="0/0")
        self.debug_progress_label.pack(side=tk.LEFT, padx=5)

        # 待发送字节显示
        self.debug_bytes_label = ttk.Label(status_frame, text="", foreground="green")
        self.debug_bytes_label.pack(side=tk.LEFT, padx=10)

        # 日志显示区域
        log_frame = ttk.LabelFrame(main_frame, text="Log Output")
        log_frame.pack(pady=5, fill=tk.BOTH, expand=True)

        self.log_text = tk.Text(log_frame, height=20, width=80)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.log_text.tag_config("error", foreground="red")  # 错误日志样式

        # 添加滚动条
        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.config(yscrollcommand=scrollbar.set)

        # 初始化执行器
        self.executor = T22I2CExecutor()
        self.device_opened = False
        self.test_running = False

        # 调试模式变量
        self.debug_mode = False
        self.debug_bytes = []  # 待发送的字节列表
        self.debug_index = 0   # 当前发送位置
        self.debug_cmd_type = None  # 当前命令类型 (WR/RD)

    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        # 创建主菜单
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Exit", command=self.root.quit)

        # 创建 Help 菜单
        self.help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=self.help_menu)
        self.help_menu.add_command(label="使用说明", command=self.show_help)

        # 延迟执行，将 Help 移到最右侧
        self.root.after(100, self._move_help_to_right)

    def _move_help_to_right(self):
        """将 Help 菜单移到最右侧"""
        menubar = self.root.nametowidget(self.root.cget('menu'))
        help_index = menubar.index("Help")
        if help_index is not None and help_index > 0:
            help_menu = self.help_menu
            menubar.delete("Help")
            menubar.add_cascade(label="Help", menu=help_menu)

    def show_help(self):
        """显示使用说明（自定义窗口，文本可复制）"""
        help_text = """========== T22 I2C Runner 使用说明 ==========

支持的命令格式:

1. 写命令: WR <reg_addr3> <length> <data...>
   例如: WR 15 00 00 04 11 22 33 44
         - 15 00 00: 寄存器地址(3字节)
         - 04: 写入4字节数据
         - 11 22 33 44: 写入的数据

2. 读命令: RD <reg_addr3> <length>
   例如: RD 15 00 00 04
         - 15 00 00: 寄存器地址(3字节)
         - 04: 读取4字节数据
         - 发送写帧: 15 00 00 04
         - 读出4字节数据

3. 随机读写测试: RAND_TEST <addr> <max_len> <count> <random>
   例如: RAND_TEST 15fd00 4 100 1
         - 15fd00: 起始地址(6位hex)
         - 4: 最大字节长度
         - 100: 测试次数
         - 1: 随机长度(0-固定长度, 1-随机1~max_len)

调试模式 (单步调试) 使用步骤:
  1. 勾选 "Enable Debug Mode"
  2. 输入命令 (如: WR 15 00 00 04 11 22 33 44)
  3. 点击 "Execute" 或按回车键准备命令
  4. 第1次点击 "Step":
     - 发送: START + 设备地址(写) + 第1个数据字节
  5. 第2-N次点击 "Step":
     - 依次发送后续数据字节
  6. 数据发送完成后，点击 "Step" 发送 STOP
  7. 点击 "Send All" 一次发送全部(START到STOP)
  8. 点击 "Reset" 复位状态

操作步骤:
  1. 先点击 "Open Device" 打开设备
  2. 输入命令(如: WR 15 00 00 04 11 22 33 44)
  3. 点击 "Execute" 或按回车键执行

或使用界面上的随机测试区域输入参数后点击 "Start Test"
=========================================="""

        # 创建自定义窗口
        help_window = tk.Toplevel(self.root)
        help_window.title("T22 I2C Runner 使用说明")
        help_window.geometry("550x500")
        help_window.transient(self.root)
        help_window.grab_set()

        # 创建文本框
        text_widget = tk.Text(help_window, wrap=tk.WORD, padx=10, pady=10, font=("Consolas", 10))
        text_widget.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)

        # 插入帮助文本
        text_widget.insert(1.0, help_text)
        text_widget.config(state=tk.DISABLED)  # 禁止编辑但允许选择

        # 添加滚动条
        scrollbar = ttk.Scrollbar(help_window, command=text_widget.yview)
        scrollbar.pack(fill=tk.Y, side=tk.RIGHT)
        text_widget.config(yscrollcommand=scrollbar.set)

        # 关闭按钮
        close_button = ttk.Button(help_window, text="关闭", command=help_window.destroy)
        close_button.pack(pady=5)

    def open_device(self):
        try:
            # 如果设备已打开，先关闭
            if self.device_opened:
                self.executor.close_master()
                self.device_opened = False

            slave_addr = int(self.slave_addr_var.get(), 16)
            # 根据选择设置I2C速率
            speed_map = {"100K": 100, "400K": 400, "1M": 1000}
            speed = speed_map.get(self.i2c_speed_var.get(), 400)
            self.executor.open_master(speed=speed)
            self.executor.open_slave(slave_addr)
            self.device_opened = True
            self.log(f"Device opened successfully. Slave: 0x{slave_addr:02X}, Speed: {speed}K")
        except Exception as e:
            self.log(f"Error opening device: {str(e)}", "error")

    def execute_command(self):
        if not self.device_opened:
            self.log("Error: Please open device first!", "error")
            return

        command = self.command_entry.get().strip()
        if not command:
            return

        # 检查是否是调试模式命令
        if self.debug_mode:
            self.log(f"\n[Debug Mode] Preparing: {command}")
            debug_bytes = self.prepare_debug_command(command)
            if debug_bytes:
                self.debug_progress_label.config(text=f"0/{len(debug_bytes)}")
                self.debug_bytes_label.config(text=f"Ready: {format_hex(debug_bytes)}")
                self.log(f"[Debug] Bytes ready: {format_hex(debug_bytes)}")
                self.log("[Debug] Step 1: Click 'Step' to send START + ADDR + first byte")
            else:
                self.log("[Debug] Error: Invalid command format", "error")
            return

        # 正常模式执行命令
        self.log(f"\n> Execute: {command}")

        try:
            parts = command.split()
            if len(parts) < 2:
                self.log("Error: Invalid command format", "error")
                return

            cmd = parts[0].upper()

            if cmd == "WR":
                # WR <addr3> <length> <data...>
                if len(parts) < 5:
                    self.log("Error: WR command format: WR <addr1> <addr2> <addr3> <length> <data...>", "error")
                    return

                reg_addr_bytes = [int(parts[i], 16) for i in range(1, 4)]
                length = int(parts[4], 16)
                data_bytes = [length] + [int(parts[i], 16) for i in range(5, 5 + length)]

                if len(parts) - 5 != length:
                    self.log(f"Error: Expected {length} data bytes, got {len(parts) - 5}", "error")
                    return

                result = self.executor.execute_wr(reg_addr_bytes, data_bytes)
                if result:
                    self.log(f"Write successful: Addr={format_hex(reg_addr_bytes)}, "
                             f"Length={length:02X}, Data={format_hex(data_bytes[1:])}")

            elif cmd == "RD":
                # RD <addr3> <length>
                if len(parts) != 5:
                    self.log("Error: RD command format: RD <addr1> <addr2> <addr3> <length>", "error")
                    return

                reg_addr_bytes = [int(parts[i], 16) for i in range(1, 4)]
                length_byte = [int(parts[4], 16)]

                # 构造写帧用于读操作
                self.log(f"Write frame: {format_hex(reg_addr_bytes)} {length_byte[0]:02X}")

                read_data = self.executor.execute_rd(reg_addr_bytes, length_byte)
                if read_data:
                    self.log(f"Read successful: Data={format_hex(read_data)}")
                else:
                    self.log("Error: Read failed or timeout", "error")

            elif cmd == "RAND_TEST":
                # RAND_TEST <start_addr> <max_length> <test_count> <random_flag>
                # 例如: RAND_TEST 15fd00 4 100 1
                # random_flag: 0-固定长度, 1-随机长度(1~max_length)
                if len(parts) != 5:
                    self.log("Error: RAND_TEST format: RAND_TEST <addr> <max_len> <count> <random(0/1)>", "error")
                    return

                start_addr = int(parts[1], 16)
                max_length = int(parts[2], 16)
                test_count = int(parts[3], 16)
                random_flag = int(parts[4], 16)

                self.run_random_test(start_addr, max_length, test_count, random_flag)

            else:
                self.log(f"Error: Unknown command '{cmd}'. Use WR, RD or RAND_TEST.", "error")

        except ValueError as e:
            self.log(f"Error: Invalid hex value - {str(e)}", "error")
        except Exception as e:
            self.log(f"Error: {str(e)}", "error")

    def start_random_test(self):
        if not self.device_opened:
            self.log("Error: Please open device first!", "error")
            return

        try:
            start_addr = int(self.start_addr_var.get(), 16)
            max_length = int(self.max_len_var.get())
            test_count = int(self.test_count_var.get())
            random_flag = 1 if self.random_len_var.get() else 0

            self.run_random_test(start_addr, max_length, test_count, random_flag)
        except ValueError:
            self.log("Error: Invalid parameter value", "error")

    def stop_random_test(self):
        self.test_running = False
        self.log("Test stopped by user")

    def run_random_test(self, start_addr, max_length, test_count, random_flag):
        self.test_running = True
        self.test_button.config(state='disabled')

        success_count = 0
        fail_count = 0
        total_bytes = 0

        self.log(f"\n========== Random Test Started ==========")
        self.log(f"Start Addr: 0x{start_addr:06X}")
        self.log(f"Max Length: {max_length}")
        self.log(f"Test Count: {test_count}")
        self.log(f"Random Length: {'Yes' if random_flag else 'No'}")
        self.log(f"I2C Log: {'ON' if self.executor.verbose else 'OFF'}")
        self.log("=" * 42)

        try:
            for i in range(test_count):
                self.root.update()

                if not self.test_running:
                    self.log(f"\n[Test interrupted at {i}/{test_count}]")
                    break

                # 生成随机长度
                if random_flag == 1:
                    length = random.randint(1, max_length)
                else:
                    length = max_length

                # 生成随机数据
                write_data = [random.randint(0, 255) for _ in range(length)]

                # 构造寄存器地址 (3字节)
                reg_addr = [
                    (start_addr >> 16) & 0xFF,
                    (start_addr >> 8) & 0xFF,
                    start_addr & 0xFF
                ]

                # 执行写操作
                data_bytes = [length] + write_data
                self.executor.execute_wr(reg_addr, data_bytes)

                # 执行读操作
                read_data = self.executor.execute_rd(reg_addr, [length])

                # 对比数据
                if read_data and list(read_data) == write_data:
                    success_count += 1
                    total_bytes += length
                else:
                    fail_count += 1
                    self.log(f"\n[{i}/{test_count}] [FAIL] 0x{start_addr:06X} len={length}")
                    self.log(f"  WR: {format_hex(write_data)}")
                    if read_data:
                        self.log(f"  RD: {format_hex(read_data)}")
                    else:
                        self.log(f"  RD: None/Timeout")
                    # 出错时停止测试
                    self.test_running = False
                    self.log("\n[STOP] Test stopped due to failure")
                    break

                # 每10000次打印一次进度
                if (i + 1) % 10000 == 0:
                    pass_rate = success_count * 100 / (i + 1)
                    self.log(f"--- Progress: {i + 1}/{test_count} --- Pass: {success_count}, Fail: {fail_count}, Rate: {pass_rate:.2f}%")

        finally:
            self.test_running = False
            self.test_button.config(state='normal')

        # 打印最终结果
        self.log("\n" + "=" * 42)
        self.log("========== Test Summary ==========")
        self.log(f"Total Tests: {success_count + fail_count}")
        self.log(f"Success: {success_count}")
        self.log(f"Failed: {fail_count}")
        self.log(f"Total Bytes Transferred: {total_bytes}")
        if success_count + fail_count > 0:
            self.log(f"Success Rate: {success_count * 100 / (success_count + fail_count):.2f}%")
        self.log("=" * 42)

    def log(self, message, level="info"):
        timestamp = time.strftime("%H:%M:%S")
        tag = "error" if level == "error" else None
        prefix = "[ERROR]" if level == "error" else ""
        self.log_text.insert(tk.END, f"\n[{timestamp}] {prefix} {message}", tag)
        self.log_text.see(tk.END)

    def toggle_verbose(self):
        """切换 I2C 通信日志开关"""
        self.executor.verbose = self.verbose_var.get()
        status = "enabled" if self.executor.verbose else "disabled"
        self.log(f"[I2C Log] {status}")

    def toggle_debug_mode(self):
        """切换调试模式"""
        self.debug_mode = self.debug_mode_var.get()
        state = 'normal' if self.debug_mode else 'disabled'
        for btn in (self.step_button, self.send_all_button, self.reset_button):
            btn.config(state=state)
        if self.debug_mode:
            self.log("[Debug Mode] Debug mode enabled - 输入命令后使用 Step/Send All/Reset 按钮控制")
        else:
            self.debug_reset()
            self.log("[Debug Mode] Debug mode disabled")

    def prepare_debug_command(self, command):
        """准备调试命令，解析命令但不执行"""
        parts = command.split()
        if len(parts) < 2:
            return None

        cmd = parts[0].upper()
        self.debug_cmd_type = cmd

        if cmd == "WR":
            if len(parts) < 5:
                return None
            reg_addr_bytes = [int(parts[i], 16) for i in range(1, 4)]
            length = int(parts[4], 16)
            data_bytes = [length] + [int(parts[i], 16) for i in range(5, 5 + length)]
            self.debug_bytes = reg_addr_bytes + data_bytes
            self.debug_index = 0  # 0 = 需要先发送地址
            return self.debug_bytes

        elif cmd == "RD":
            if len(parts) != 5:
                return None
            reg_addr_bytes = [int(parts[i], 16) for i in range(1, 4)]
            length = int(parts[4], 16)
            # RD 命令需要先发送写帧 (地址+长度)
            self.debug_bytes = reg_addr_bytes + [length]
            self.debug_rd_length = length  # 保存读取长度
            self.debug_rd_addr = reg_addr_bytes  # 保存读地址
            self.debug_index = 0  # 0 = 需要先发送地址
            return self.debug_bytes

        return None

    def debug_step(self):
        """单步发送一个字节或完成I2C事务"""
        if not self.device_opened:
            self.log("[Debug] Error: Please open device first!", "error")
            return

        if self.debug_index == -1:
            # 已发送所有数据，等待发送 STOP
            self.executor.step_write_stop()
            self.log("[Debug] STOP condition sent")
            self.debug_reset()
            return

        if self.debug_index == 0:
            # 第一步：发送 START + 设备地址(写) + 第一个数据字节
            self.executor.step_write_start([self.debug_bytes[0]])
            self.debug_index = 1  # 切换到发送后续数据模式
            self.debug_progress_label.config(text=f"1/{len(self.debug_bytes)}")
            self.debug_bytes_label.config(
                text=f"Sent: 0x{self.debug_bytes[0]:02X} | Remain: {format_hex(self.debug_bytes[1:])}"
            )
            self.log(f"[Debug] START + ADDR + 0x{self.debug_bytes[0]:02X} sent. Continue with data bytes...")
            return

        if self.debug_index >= len(self.debug_bytes):
            # 所有数据字节已发送，现在发送 STOP
            self.executor.step_write_stop()
            self.log("[Debug] STOP condition sent")
            self.debug_reset()
            return

        # 发送数据字节
        current_byte = self.debug_bytes[self.debug_index]
        self.executor.step_write_data(current_byte)

        self.debug_index += 1

        # 更新显示
        self.debug_current_label.config(text=f"0x{current_byte:02X}")
        self.debug_progress_label.config(text=f"{self.debug_index}/{len(self.debug_bytes)}")

        # 显示已发送和待发送
        sent = self.debug_bytes[:self.debug_index]
        remaining = self.debug_bytes[self.debug_index:]
        self.debug_bytes_label.config(
            text=f"Sent: {format_hex(sent)} | Remain: {format_hex(remaining)}"
        )

        # 检查是否发送完成
        if self.debug_index >= len(self.debug_bytes):
            self.log("[Debug] All data bytes sent! Click Step to send STOP")


    def debug_read_response(self):
        """读取 RD 命令的响应数据"""
        read_data = self.executor.read_packet(self.debug_rd_length)
        if read_data:
            self.log(f"[Debug] Read response: {format_hex(read_data)}")
        else:
            self.log("[Debug] Read response: None/Timeout", "error")

    def debug_send_all(self):
        """发送全部字节，然后发送 STOP"""
        if not self.device_opened:
            self.log("[Debug] Error: Please open device first!", "error")
            return

        if not self.debug_bytes:
            self.log("[Debug] No command prepared. Enter a command first.", "error")
            return

        # 第一步：发送 START + 设备地址 + 第一个数据字节
        self.executor.step_write_start([self.debug_bytes[0]])
        self.log(f"[Debug] START + ADDR + 0x{self.debug_bytes[0]:02X} sent")

        # 发送剩余数据字节
        for byte in self.debug_bytes[1:]:
            self.executor.step_write_data(byte)
            self.log(f"[Debug] DATA 0x{byte:02X}")

        # 发送 STOP
        self.executor.step_write_stop()
        self.log("[Debug] STOP condition sent")

        self.log(f"[Debug] Sent all: {format_hex(self.debug_bytes)}")

        # 如果是读命令，发送完成后需要读取数据
        if self.debug_cmd_type == "RD":
            self.root.after(50, self.debug_read_response)

        self.debug_reset()

    def debug_reset(self):
        """复位调试状态"""
        self.debug_bytes = []
        self.debug_index = 0
        self.debug_cmd_type = None
        self.debug_current_label.config(text="--")
        self.debug_progress_label.config(text="0/0")
        self.debug_bytes_label.config(text="")

    def clear_log(self):
        self.log_text.delete("1.0", tk.END)
        self.show_help()


if __name__ == "__main__":
    root = tk.Tk()
    app = T22RunnerApp(root)
    root.mainloop()
