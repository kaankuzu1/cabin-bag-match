"""The graphics processor does one thing at a time: finding people and bags, or comparing how they look."""
import threading

GPU = threading.Lock()
