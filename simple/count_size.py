import os
import zipfile
import gzip

def find_file(folder):

    for binary in os.listdir(folder):
        if os.path.isdir(os.path.join(folder,binary)):
            count = 0
            for parent,folders,files in os.walk(os.path.join(folder,binary)):
                for file in files:
                    if file.endswith('.csv.gz'):
                        with gzip.open(os.path.join(parent,file),'rb') as f:
                            for line in f:
                                num = line.split(b',')
                                if len(num)>=6 and num[6].strip(b'"').isalnum():
                                    count += int(num[6].strip(b'"'))
            print(binary,count/1024/1024/1024/1024, "TB")



if __name__ == '__main__':

    find_file(r'H:\xxx\poseidon')