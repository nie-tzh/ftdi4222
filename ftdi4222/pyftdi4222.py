import ft4222
import ft4222.I2CMaster
from ft4222.GPIO import Port, Dir
from binascii import hexlify
from collections import namedtuple
from logging import getLogger
from struct import calcsize as scalc, pack as spack, unpack as sunpack
from threading import Lock
from typing import Any, Iterable, Mapping, Optional, Tuple, Union

class I2cIOError(IOError):
    """I2c I/O error"""
    print(IOError)
    
class I2cPort:
    FORMATS = {scalc(fmt): fmt for fmt in 'BHI'}

    def __init__(self, controller: 'I2cController', address: int):
        self._controller = controller
        self._address = address
        self._shift = 0
        self._endian = '<'
        self._format = 'B'

    def configure_register(self,
                           bigendian: bool = False, width: int = 1) -> None:
        """Reconfigure the format of the slave address register (if any)

            :param bigendian: True for a big endian encoding, False otherwise
            :param width: width, in bytes, of the register
        """
        try:
            self._format = self.FORMATS[width]
        except KeyError as exc:
            raise I2cIOError('Unsupported integer width') from exc

        self._endian = '>' if bigendian else '<'

    def shift_address(self, offset: int):
        """Tweak the I2C slave address, as required with some devices
        """
        I2cController.validate_address(self._address+offset)
        self._shift = offset

    def read(self, readlen: int = 0, relax: bool = True,
             start: bool = True) -> bytes:
        """Read one or more bytes from a remote slave

           :param readlen: count of bytes to read out.
           :param relax: whether to relax the bus (emit STOP) or not
           :param start: whether to emit a start sequence (w/ address)
           :return: byte sequence of read out bytes
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid
        """
        return self._controller.read(
            self._address+self._shift if start else None,
            readlen=readlen, relax=relax)

    def read_ex(self, readlen: int = 0, 
             flag: int = ft4222.I2CMaster.Flag.REPEATED_START, start: bool = True) -> bytes:
        """Read one or more bytes from a remote slave

           :param readlen: count of bytes to read out.
           :param relax: whether to relax the bus (emit STOP) or not
           :param start: whether to emit a start sequence (w/ address)
           :return: byte sequence of read out bytes
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid
        """
        return self._controller.read_ex(
            self._address+self._shift if start else None,
            readlen=readlen, flag=flag)

    def write(self, out: Union[bytes, bytearray, Iterable[int]],
              relax: bool = True, start: bool = True) -> None:
        """Write one or more bytes to a remote slave

           :param out: the byte buffer to send
           :param relax: whether to relax the bus (emit STOP) or not
           :param start: whether to emit a start sequence (w/ address)
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid
        """
        return self._controller.write(
            self._address+self._shift if start else None,
            out, relax=relax)


    def read_from(self, regaddr: int, readlen: int = 0,
                  relax: bool = True, start: bool = True) -> bytes:
        """Read one or more bytes from a remote slave

           :param regaddr: slave register address to read from
           :param readlen: count of bytes to read out.
           :param relax: whether to relax the bus (emit STOP) or not
           :param start: whether to emit a start sequence (w/ address)
           :return: data read out from the slave
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid
        """
        return self._controller.exchange(
            self._address+self._shift if start else None,
            out=self._make_buffer(regaddr), readlen=readlen, relax=relax)

    def write_to(self, regaddr: int,
                 out: Union[bytes, bytearray, Iterable[int]],
                 relax: bool = True, start: bool = True):
        """Read one or more bytes from a remote slave

           :param regaddr: slave register address to write to
           :param out: the byte buffer to send
           :param relax: whether to relax the bus (emit STOP) or not
           :param start: whether to emit a start sequence (w/ address)
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid
        """
        return self._controller.write(
            self._address+self._shift if start else None,
            out=self._make_buffer(regaddr, out), relax=relax)
                        

    def _make_buffer(self, regaddr: int,
                     out: Union[bytes, bytearray, Iterable[int], None] = None)\
                     -> bytes:
        data = bytearray()
        data.extend(spack('%s%s' % (self._endian, self._format), regaddr))
        if out:
            data.extend(out)
        return bytes(data)
        
    def set_baud(self, baud):
        self._controller.set_baud(baud)

        
class I2cController:
    PAYLOAD_MAX_LENGTH = 0xFF00  # 16 bits max (- spare for control)
    HIGHEST_I2C_ADDRESS = 0x7F

    def __init__(self):
        self._lock = Lock()
        self.log = getLogger('pyftdi4222.i2c')
        self._slaves = {}
        self._frequency = 0.0
        self._ftdi4222 = None
        self._gpio = None

    def configure(self, url: str,
                  **kwargs: Mapping[str, Any]) -> None:
        self._ftdi4222 = ft4222.openByDescription(url)  
        print("ft4222 version:")
        print(self._ftdi4222.libVersion)
        self._ftdi4222.i2cMaster_Init(400) #400K
        self._ftdi4222.setTimeouts(1000000,1000000) #setTimeouts(read_timeout, write_timeout) in ms    
        self._gpio = ft4222.openByDescription('FT4222 B')
        # use GPIO2 as gpio (not suspend out)
        self._gpio.setSuspendOut(False)
        # use GPIO3 as gpio (not wakeup)
        self._gpio.setWakeUpInterrupt(False)

    def test_gpio(self):

        for i in range(10):
            ############################
            self._gpio.gpio_Init(gpio2 = Dir.OUTPUT, gpio3 = Dir.OUTPUT)
            self._gpio.gpio_Write(2, 1)
            self._gpio.gpio_Write(3, 1)
            self._gpio.gpio_Init(gpio2 = Dir.INPUT, gpio3 = Dir.INPUT)
            print("P2:", self._gpio.gpio_Read(2))
            print("P3:", self._gpio.gpio_Read(3))
            if self._gpio.gpio_Read(2) != 1:
                print("gpio2 set 1 error")
            if self._gpio.gpio_Read(3) != 1:
                print("gpio3 set 1 error")

            ############################
            self._gpio.gpio_Init(gpio2 = Dir.OUTPUT, gpio3 = Dir.OUTPUT)
            self._gpio.gpio_Write(2, 0)
            self._gpio.gpio_Write(3, 0)
            self._gpio.gpio_Init(gpio2 = Dir.INPUT, gpio3 = Dir.INPUT)
            print("P2:", self._gpio.gpio_Read(2))
            print("P3:", self._gpio.gpio_Read(3))
            if self._gpio.gpio_Read(2) != 0:
                print("gpio2 set 0 error")
            if self._gpio.gpio_Read(3) != 0:
                print("gpio3 set 0 error")
        
    def set_gpio_dir(self, p2_dir: int, p3_dir: int):
        #self.test_gpio()
        self._gpio.gpio_Init(gpio2 = p2_dir, gpio3 = p3_dir)

        
    def wr_gpio(self, io_num: int, io_val: int):
        print("gpio_Write", io_num, " io_val:", io_val)
        self._gpio.gpio_Write(io_num, io_val)
        
    def rd_gpio(self, io_num: int):
        return self._gpio.gpio_Read(io_num)
        
        
    def get_port(self, address: int) -> I2cPort:
        """Obtain an I2cPort to drive an I2c slave.

           :param address: the address on the I2C bus
           :return: an I2cPort instance
        """
        if not self._ftdi4222:
            raise I2cIOError("FTDI4222 controller not initialized")
        self.validate_address(address)
        if address not in self._slaves:
            self._slaves[address] = I2cPort(self, address)
        return self._slaves[address]

    @classmethod
    def validate_address(cls, address: Optional[int]) -> None:
        """Assert an I2C slave address is in the supported range.
           None is a special bypass address.

           :param address: the address on the I2C bus
           :raise I2cIOError: if the I2C slave address is not supported
        """
        if address is None:
            return
        if address > cls.HIGHEST_I2C_ADDRESS:
            raise I2cIOError("No such I2c slave: 0x%02x" % address)

    def read(self, address: int, readlen: int = 1,
             relax: bool = True) -> bytes:
        """Read one or more bytes from a remote slave

           :param address: the address on the I2C bus, or None to discard start
           :param readlen: count of bytes to read out.
           :param relax: not used
           :return: read bytes
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid

           Address is a logical slave address (0x7f max)

           Most I2C devices require a register address to read out
           check out the exchange() method.
        """
        self.validate_address(address)
        
        data = self._ftdi4222.i2cMaster_Read(address, readlen)
        #print("read back:",data)
        return data
        
    def read_ex(self, address: int, readlen: int = 1,
             flag: int = ft4222.I2CMaster.Flag.REPEATED_START) -> bytes:
        self.validate_address(address)
        
        data = self._ftdi4222.i2cMaster_ReadEx(address, flag, readlen)
        return data
            
    def write(self, address: int, out: Union[bytes, bytearray, Iterable[int]],
              relax: bool = True) -> None:
        """Write one or more bytes to a remote slave

           :param address: the address on the I2C bus, or None to discard start
           :param out: the byte buffer to send
           :param relax: whether to relax the bus (emit STOP) or not
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid

           Address is a logical slave address (0x7f max)

           Most I2C devices require a register address to write into. It should
           be added as the first (byte)s of the output buffer.
        """
        self.validate_address(address)
        self._ftdi4222.i2cMaster_Write(address, out)
            
    def exchange(self, address: int,
                 out: Union[bytes, bytearray, Iterable[int]],
                 readlen: int = 0, relax: bool = True) -> bytes:
        """Send a byte sequence to a remote slave followed with
           a read request of one or more bytes.

           This command is useful to tell the slave what data
           should be read out.

           :param address: the address on the I2C bus, or None to discard start
           :param out: the byte buffer to send
           :param readlen: count of bytes to read out.
           :param relax: whether to relax the bus (emit STOP) or not
           :return: read bytes
           :raise I2cIOError: if device is not configured or input parameters
                              are invalid

           Address is a logical slave address (0x7f max)
        """
        self.validate_address(address)
        if readlen < 1:
            raise I2cIOError('Nothing to read')
        if readlen > (self.PAYLOAD_MAX_LENGTH/3-1):
            raise I2cIOError("Input payload is too large")
        if(len(out) < 2):
            print("error write len should > 1, here is ", len(out))
            return
            
        self._ftdi4222.i2cMaster_WriteEx(address, ft4222.I2CMaster.Flag.START, out[0:-1])
        self._ftdi4222.i2cMaster_WriteEx(address, ft4222.I2CMaster.Flag.STOP, out[-1])
        
        if readlen < 2:
            raise I2cIOError('should read at least 2 byte here')
        data = self._ftdi4222.i2cMaster_ReadEx(address, ft4222.I2CMaster.Flag.REPEATED_START, readlen-1)
        data += self._ftdi4222.i2cMaster_ReadEx(address, ft4222.I2CMaster.Flag.STOP, 1)
        return data
    
    def set_baud(self, baud):
        if (baud >= 100000):
            baud = baud / 1000
        print("baud:", baud, "kbps")
        self._ftdi4222.i2cMaster_Init(baud)
    