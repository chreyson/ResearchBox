"""Local native folder chooser, invoked only on explicit user request."""

import sys
import tkinter as tk
from tkinter import filedialog

if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    print(
        filedialog.askdirectory(
            parent=root,
            title="选择空文件夹存放 ResearchBox 数据",
            initialdir=sys.argv[1],
        )
    )
    root.destroy()
