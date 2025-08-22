import pyttsx4
from io import BytesIO
from pydub import AudioSegment
from pydub.playback import play
import os
import sys

engine = pyttsx4.init()
rate = engine.getProperty('rate')
engine.setProperty('rate',300)
engine.say('错误，com2连接失败')

engine.setProperty('rate',400)
engine.say('错误，com2连接失败')
engine.runAndWait()

#the bs is raw data of the audio.
