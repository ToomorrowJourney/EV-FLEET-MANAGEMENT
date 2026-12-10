"""Plot the closed holdout confusion matrices for use in the thesis."""
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import NullLocator
import numpy as np

metrics=Path(sys.argv[1])
out=Path(sys.argv[2])
m=json.loads(metrics.read_text(encoding="utf-8"))["metrics"]["test"]
models=[("svm","SVM RBF"),("decision_tree","Decision Tree"),("random_forest","Random Forest"),("hard_voting","Hard voting")]
fig,axes=plt.subplots(2,2,figsize=(9.5,7.5),layout="constrained")
fig.suptitle("IFD trên tập kiểm thử độc lập",fontsize=19,fontweight="bold",x=.06,ha="left")
for ax,(key,label) in zip(axes.flat,models):
    record=m[key]
    matrix=np.asarray(record["confusion_matrix"])
    fraction=matrix/matrix.sum(axis=1,keepdims=True)
    ax.imshow(fraction,vmin=0,vmax=1,cmap="BuGn")
    ax.set_title(f"{label}   ·   F1 bất thường {record['anomaly_f1']:.3f}",fontsize=11,pad=10,loc="left")
    ax.set(xticks=[0,1],xticklabels=["NORMAL","ANOMALOUS"],yticks=[0,1],yticklabels=["NORMAL","ANOMALOUS"],
           xlabel="Nhãn dự đoán",ylabel="Nhãn mô phỏng")
    ax.tick_params(length=0,labelsize=9)
    for y in range(2):
        for x in range(2):
            ax.text(x,y,f"{matrix[y,x]:,}\n{fraction[y,x]:.1%}",ha="center",va="center",
                    color="white" if fraction[y,x]>.60 else "#123b39",fontsize=10,fontweight="bold")
    ax.spines[:].set_visible(False)
fig.text(.06,.005,"87.328 mẫu · 2 xe ảo holdout · màu theo tỷ lệ hàng · proxy điện áp/nhiệt độ CELL",fontsize=9,color="#46625f")
fig.get_layout_engine().set(rect=(0,.035,1,.965))
out.parent.mkdir(parents=True,exist_ok=True)
fig.savefig(out,dpi=180,facecolor="white")

