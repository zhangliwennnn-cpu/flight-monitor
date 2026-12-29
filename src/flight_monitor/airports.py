"""City codes and airports shared by the search picker and fare reports."""

AIRPORT_CATALOG: list[dict] = []


def _group(region: str, country: str, entries: str) -> None:
    for line in entries.strip().splitlines():
        code, city, suffix, aliases = line.split(maxsplit=3)
        name = city + suffix
        AIRPORT_CATALOG.append(dict(code=code, city=city, name=name, country=country,
                                    region=region, keywords=f"{aliases} {city} {suffix} {code.lower()}"))


_group("中国大陆", "中国", """
SZX 深圳 宝安 shenzhen sz baoan
HRB 哈尔滨 太平 haerbin harbin heb
PEK 北京 首都 beijing bj shoudu
PKX 北京 大兴 beijing bj daxing
BJS 北京 (全部机场) beijing bj
PVG 上海 浦东 shanghai sh pudong
SHA 上海 虹桥 shanghai sh hongqiao
CAN 广州 白云 guangzhou gz baiyun
CTU 成都 双流 chengdu cd shuangliu
TFU 成都 天府 chengdu cd tianfu
CKG 重庆 江北 chongqing cq
XIY 西安 咸阳 xian xa
WUH 武汉 天河 wuhan wh
TAO 青岛 胶东 qingdao qd
TNA 济南 遥墙 jinan jn
XMN 厦门 高崎 xiamen xm
FOC 福州 长乐 fuzhou fz
HGH 杭州 萧山 hangzhou hz
NKG 南京 禄口 nanjing nj
CSX 长沙 黄花 changsha cs
KMG 昆明 长水 kunming km
CGO 郑州 新郑 zhengzhou zz
URC 乌鲁木齐 天山 wulumuqi urumqi wlmq 地窝堡
TSN 天津 滨海 tianjin tj
SYX 三亚 凤凰 sanya sy
HAK 海口 美兰 haikou hk
DLC 大连 周水子 dalian dl
SHE 沈阳 桃仙 shenyang sy
NTG 南通 兴东 nantong nt
JJN 泉州 晋江 quanzhou qz
ZUH 珠海 金湾 zhuhai zh
SWA 揭阳 潮汕 jieyang jy shantou 汕头
WUX 无锡 硕放 wuxi wx 苏州
CGQ 长春 龙嘉 changchun cc
NGB 宁波 栎社 ningbo nb
NNG 南宁 吴圩 nanning nn
KWL 桂林 两江 guilin gl
KWE 贵阳 龙洞堡 guiyang gy
KHN 南昌 昌北 nanchang nc
HFE 合肥 新桥 hefei hf
SJW 石家庄 正定 shijiazhuang sjz
TYN 太原 武宿 taiyuan ty
HET 呼和浩特 白塔 huhehaote hhht hohhot
LHW 兰州 中川 lanzhou lz
INC 银川 河东 yinchuan yc
XNN 西宁 曹家堡 xining xn
LXA 拉萨 贡嘎 lasa ls lhasa
YNT 烟台 蓬莱 yantai yt
WEH 威海 大水泊 weihai wh
WNZ 温州 龙湾 wenzhou wz
CZX 常州 奔牛 changzhou cz
YIH 宜昌 三峡 yichang yc
YCU 运城 盐湖 yuncheng yc
KHG 喀什 徕宁 kashi ks
LJG 丽江 三义 lijiang lj
XUZ 徐州 观音 xuzhou xz
JHG 西双版纳 嘎洒 xishuangbanna xsbn
DLU 大理 凤仪 dali dl
YIW 义乌 机场 yiwu yw
""")
_group("港澳台", "中国", """
HKG 香港 国际机场 hongkong xianggang xg 赤鱲角
MFM 澳门 国际机场 macau aomen am
TPE 台北 桃园 taipei taibei tb 台湾
TSA 台北 松山 taipei taibei tb 台湾
KHH 高雄 国际机场 kaohsiung gaoxiong gx 台湾
""")
_group("东亚", "日本", """
TYO 东京 (全部机场) tokyo dongjing dj japan riben
NRT 东京 成田 tokyo dongjing dj narita chengtian japan riben
HND 东京 羽田 tokyo dongjing dj haneda yutian japan riben
KIX 大阪 关西 osaka daban db kansai guanxi 京都 japan riben
OSA 大阪 (全部机场) osaka daban db japan riben
CTS 札幌 新千岁 sapporo zhahuang 北海道 japan riben
FUK 福冈 机场 fukuoka fugang 九州 japan riben
OKA 冲绳 那霸 okinawa chongsheng naha japan riben
NGO 名古屋 中部 nagoya mingguwu mgw japan riben
""")
_group("东亚", "韩国", """
ICN 首尔 仁川 seoul shouer se incheon renchuan korea hanguo
GMP 首尔 金浦 seoul shouer se gimpo korea hanguo
PUS 釜山 金海 busan fushan korea hanguo
CJU 济州 国际机场 jeju jizhou korea hanguo
""")
_group("东南亚", "新加坡", "SIN 新加坡 樟宜 singapore xjp xinjiapo changi")
_group("东南亚", "泰国", """
BKK 曼谷 素万那普 bangkok mangu mg thailand
DMK 曼谷 廊曼 bangkok mangu mg thailand
HKT 普吉 国际机场 phuket puji 普吉岛 thailand
CNX 清迈 国际机场 chiangmai qingmai thailand
""")
_group("东南亚", "马来西亚", """
KUL 吉隆坡 国际机场 kuala lumpur jilongpo jlp malaysia
PEN 槟城 国际机场 penang bincheng bc malaysia
""")
_group("东南亚", "越南", """
SGN 胡志明市 新山一 ho chi minh huzhimingshi 西贡 vietnam
HAN 河内 内排 hanoi henei vietnam
""")
_group("东南亚", "印度尼西亚", "DPS 巴厘岛 伍拉赖 bali balidao 登巴萨 印尼")
_group("东南亚", "菲律宾", "MNL 马尼拉 尼诺伊阿基诺 manila mnl")
_group("欧洲", "英国", "LHR 伦敦 希思罗 london lundun heathrow")
_group("欧洲", "法国", "CDG 巴黎 戴高乐 paris bali")
_group("欧洲", "德国", "FRA 法兰克福 机场 frankfurt falankefu")
_group("欧洲", "荷兰", "AMS 阿姆斯特丹 史基浦 amsterdam amusitedan")
_group("欧洲", "意大利", "FCO 罗马 菲乌米奇诺 rome luoma")
_group("欧洲", "西班牙", "MAD 马德里 巴拉哈斯 madrid madeli")
_group("欧洲", "瑞士", "ZRH 苏黎世 机场 zurich sulishi")
_group("大洋洲", "澳大利亚", """
SYD 悉尼 金斯福德史密斯 sydney xini 澳洲
MEL 墨尔本 泰勒马林 melbourne moerben 澳洲
""")
_group("大洋洲", "新西兰", "AKL 奥克兰 国际机场 auckland aokelan")
_group("北美洲", "美国", """
LAX 洛杉矶 国际机场 los angeles luoshanji lsj
SFO 旧金山 国际机场 san francisco jiujinshan 三藩市
JFK 纽约 肯尼迪 new york niuyue nyc
""")
_group("北美洲", "加拿大", "YVR 温哥华 国际机场 vancouver wengehua")

CITIES = {a["code"]: a["city"] for a in AIRPORT_CATALOG}
MAINLAND_CITIES = {a["code"]: a["city"] for a in AIRPORT_CATALOG if a["region"] == "中国大陆"}


def city_label(code: str) -> str:
    return f"{CITIES[code]} {code}" if code in CITIES else code
