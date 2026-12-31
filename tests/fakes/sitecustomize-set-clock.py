"""파이썬 명령이 읽는 지금 시각을 TEST_NOW(epoch 초)로 고정한다"""
import os
import time

time.time = lambda: float(os.environ["TEST_NOW"])
