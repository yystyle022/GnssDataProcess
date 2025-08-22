import time
import logging
import serial

wrs=[3,7,9,12,14,16,18,20,22,24,26,28,30]
sers=[]
files = []
logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler()])
for i in wrs :
    sers.append(serial.Serial(port='COM'+str(i),baudrate=115200,timeout=0,write_timeout=0))
    files.append(open('H:/test/test'+str(i)+'.txt','ab'))

while True :
    s=time.time()
    t=time.strftime("%H%M%S",time.localtime(s)).encode()
    for ix,ser in enumerate(sers):

        try:
            ser.write(b'$GNGGA,'+t+b',4000.5156700,N,11601.9144170,E,1,13,1.0,10.979,M,-9.979,M,0.1,0000*78\r\n\r\n')
        except serial.serialutil.SerialTimeoutException:
            print(ser,'timeout w')
        try:
            d=ser.read_all()
            files[ix].write(d)
            logging.info(f"{ser.name} : {len(d)}")
            # print(f"{ser.name} : {len(d)}")
        except serial.serialutil.SerialTimeoutException:
            print(ser,'timeout r')

        # ser.flush()
    if time.time()-s<1:
        time.sleep(1-time.time()+s)
    #time.sleep(0.5)
