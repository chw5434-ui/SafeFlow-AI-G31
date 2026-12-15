# Source verification log (2026-12-14)

Each generator parameter's source was looked up again. "Confirmed" means the value appears in the
source as cited; "not re-checked" means the source was not opened this time and the value is kept as
originally cited.

| Claim in config.py / slides | Source looked up | Result |
|---|---|---|
| Adult mean 1.29 m/s, elderly mean 1.13 m/s | Han, Cho, Mun, Yun & Park (2020), "Improvement of Pedestrian Speed Criteria for the Pedestrian Green Interval at Silver Zone", J. Korea Inst. ITS 19(4), 45-54. https://koreascience.kr/article/JAKO202025551105671.page | Confirmed in the abstract; the results section gives 1.28 and 1.12 m/s (Park Jihu, full text pp. 50-51, 53) |
| 15th percentile: general 1.00 m/s, elderly 0.85 m/s | same | Confirmed: 1.00 and 0.85 m/s in the results (full text) |
| Cane / wheelchair users 15th percentile 0.73 m/s | same | Confirmed |
| "4,429 pedestrians" | same | **Wrong**: the full text reports 4,857 pedestrians. Fix the slide and `config.py` comment |
| Child about 1.08 m/s, age estimated visually | Park, Cho & Han (2019), KoreaScience CFKO201904533864584, citing Park et al. | Seen only as a citation; the code uses 1.05 m/s, an assumption between this and pre-schoolers' 0.88 m/s |
| Korean signal manual: 1.0 m/s, start-up 4-7 s | same 2019 paper, citing the National Police Agency signal manual | Confirmed |
| US 15th percentile: younger 1.25 m/s, older 0.97 m/s | Knoblauch, Pietrucha & Nitzburg (1996), TRR 1538, 27-38. https://pure.psu.edu/en/publications/field-studies-of-pedestrian-walking-speed-and-start-up-time/ | Confirmed |
| Crossing speed is higher than normal walking speed | Montufar, Arango et al. (2007), "Pedestrians' normal walking speed and speed when crossing a street", TRR 2002, doi:10.3141/2002-12 | Confirmed |
| Sudden speed changes occur at signalized crosswalks | Alhajyaseen & Iryo-Asano (2017), Safety Science 91, doi:10.1016/j.ssci.2016.09.002 | Confirmed (existence; the sizes used are assumptions) |
| SinD: drone dataset, signalized intersections, public sample of Tianjin, Chongqing, Changchun, Xi'an | Xu et al. (2022), IEEE ITSC; https://github.com/SOTIF-AVLab/SinD | Confirmed |
| FHWA cane 0.80 m/s, walker 0.63 m/s | FHWA pedestrian and bicycle safety course, lesson 8 | Not re-checked |
| Children running 17.2 % / walking 66.7 % | Osuret et al. (2024) Inj. Prev. 30; Trans. Res. F 58 (2018) | Not re-checked |
