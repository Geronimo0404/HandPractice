# Geometry subset adapted from Hand-thesia common.py (MIT, see licenses/Hand-thesia.txt).
from midi_loader import LOWEST_PIANO_KEY,HIGHEST_PIANO_KEY,is_black_key
from dataclasses import dataclass
@dataclass
class Rect:
    def __iter__(self):return iter((self.x,self.y,self.w,self.h))
    x:int
    y:int
    w:int
    h:int
    @property
    def left(self):return self.x
    @property
    def right(self):return self.x+self.w
    @property
    def top(self):return self.y
    @property
    def bottom(self):return self.y+self.h
    @property
    def centerx(self):return self.x+self.w//2
    @property
    def centery(self):return self.y+self.h//2
KEY_LEN_WW=5.6
_BLACK_OFFSETS = {1: -0.12, 3: 0.12, 6: -0.14, 8: 0.0, 10: 0.14}
class Keyboard:
    def __init__(self, rect: Rect, low=LOWEST_PIANO_KEY, high=HIGHEST_PIANO_KEY, style=None):
        self.low, self.high = low, high
        self.style = "realistic"
        self.layout(rect)

    def layout(self, rect: Rect):
        self.rect = rect
        self._base = None
        self.tails = {}              # equal keys: pitch -> Rect of a white key's back (between the blacks)
        self.lane_shade = []         # equal keys: (x, width) of the lanes above white keys
        self.style = "realistic"
        self.layout(rect)

    def layout(self, rect: Rect):
        self.rect = rect
        self._base = None
        self.tails = {}              # equal keys: pitch -> Rect of a white key's back (between the blacks)
        self.lane_shade = []         # equal keys: (x, width) of the lanes above white keys
        if self.style == "equal" and self.low == LOWEST_PIANO_KEY and self.high == HIGHEST_PIANO_KEY:
            return self._layout_equal(rect)
        self.style = "realistic"
        whites = [p for p in range(self.low, self.high + 1) if not is_black_key(p)]
        self.white_w = rect.w / len(whites)
        self.black_w = self.white_w * 0.6
        self.black_h = int(rect.h * 0.63)

        self.key_rects = {}          # pitch -> Rect of the key itself
        self.lanes = {}              # pitch -> (x, width) for falling notes
        self.lane_lines = []         # x positions of faint guides at each C and F
        white_index = 0
        for p in range(self.low, self.high + 1):
            if is_black_key(p):
                boundary = rect.x + white_index * self.white_w
                x = boundary - self.black_w / 2 + _BLACK_OFFSETS[p % 12] * self.black_w
                r = Rect(round(x), rect.y, round(self.black_w), self.black_h)
                self.key_rects[p] = r
                self.lanes[p] = (r.x, r.w)
            else:
                x0 = round(rect.x + white_index * self.white_w)
                x1 = round(rect.x + (white_index + 1) * self.white_w)
                self.key_rects[p] = Rect(x0, rect.y, x1 - x0, rect.h)
                pad = max(1, round(self.white_w * 0.08))
                self.lanes[p] = (x0 + pad, x1 - x0 - 2 * pad)
                if p % 12 in (0, 5):
                    self.lane_lines.append(x0)
                white_index += 1

