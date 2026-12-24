import tkinter as tk

root = tk.Tk()
root.withdraw()

# Window 1: with transient
top1 = tk.Toplevel(root)
top1.title("Transient")
top1.transient(root)
top1.resizable(True, True)
top1.update()

# Window 2: without transient
top2 = tk.Toplevel(root)
top2.title("Non-transient")
top2.resizable(True, True)
top2.update()

print("top1 attributes:", top1.wm_attributes())
print("top2 attributes:", top2.wm_attributes())

# Test maximizing top2:
top2.state("zoomed")
top2.update()
print("top2 state:", top2.state())

top1.destroy()
top2.destroy()
root.destroy()
print("TEST DONE")
