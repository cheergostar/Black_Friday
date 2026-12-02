# 开发自测参考输出

safe=全原价，uniform90=全9折，baseline80=全8折计分参照。
comparison.csv使用公开开发种子、2000次模拟，比较需求乘0.8/1/1.2的GMV、补贴和得分。需求倍数是压力情景，不是保证区间。
*_result.json为中心情景完整结果。用开发包根目录运行：

```text
python evaluate_local.py examples/safe.csv --out my_safe.json
python evaluate_local.py examples/baseline80.csv --traffic 1.2 --out my_high.json
```

同一环境相同配置可复算；跨NumPy版本允许数值末位差异。所有示例均为开发场景，不代表正式成绩。budget是名义预算，budget_limit是加2,000美元容差的判定上限；nominal_over_budget是名义超支，over_budget仅是计罚超支。
