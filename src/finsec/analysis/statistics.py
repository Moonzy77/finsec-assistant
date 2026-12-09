from fractions import Fraction
from bisect import bisect_left,insort

def median_sorted(values: list[int]) -> Fraction:
    n=len(values)
    if not n: raise ValueError('Нет данных')
    return Fraction(values[n//2]) if n%2 else Fraction(values[n//2-1]+values[n//2],2)

def maximal_windows(series,window):
    times=series.times; n=len(times); l=r=0; last=-1
    while l<n:
        while r<n and times[r]-times[l]<=window: r+=1
        if r>last: yield l,r; last=r
        t=times[l]
        while l<n and times[l]==t: l+=1

def add_sorted(values,x): insort(values,x)
def remove_sorted(values,x): values.pop(bisect_left(values,x))
