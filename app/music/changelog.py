"""My Music 更新日志数据: 每个版本 = 一批改动的合并, 文案站在使用者视角,
一条一句话 (2026-09-21 用户定的规矩, test_music_changelog 有断言把着)。

不逐提交记版本 (一个版本可以同时含多个修复和多个功能); 版本号 x.y.z ——
x 大改版 · y 新功能 · z 问题修复, 新批次加在最上面 (新→老)。
听歌应用自己的版本线 (2026-09-14 起与 My Tesla 的更新日志各自独立)。
条目按版本段分家: 1.9 线 (1.9.0 起, 活跃) / 1.8 前段 (1.8.116 起, 活跃) / 1.8.106–1.8.115 / 1.8.96–1.8.105 /
1.8.86–1.8.95 / 1.8.76–1.8.85 / 1.8.67–1.8.75 / 1.8.59–1.8.66 /
1.8.40–1.8.58 / 1.8.33–1.8.39 / 1.8.25–1.8.32 / 1.8.19–1.8.24 / 1.8.17–1.8.18 /
1.8 中段 (1.8.14–1.8.16、1.8.10–1.8.13 和 1.8.5–1.8.9 三段) / 1.8 后半 (1.8.0–1.8.4) /
1.7 / 1.4–1.6 / 1.0–1.3 各一个数据文件 (1.8 线 2026-09-18/19/20/23/25/28/29/30 + 10-26 超重拆了十四次)。
"""
from typing import Final

from ..schemas import ChangelogVersion
from .changelog_versions_1_0_to_1_3 import VERSIONS_1_0_TO_1_3
from .changelog_versions_1_4_to_1_6 import VERSIONS_1_4_TO_1_6
from .changelog_versions_1_7 import VERSIONS_1_7
from .changelog_versions_1_8 import VERSIONS_1_8
from .changelog_versions_1_9 import VERSIONS_1_9
from .changelog_versions_1_8_160_to_167 import \
    VERSIONS_1_8_160_TO_167
from .changelog_versions_1_8_152_to_158 import \
    VERSIONS_1_8_152_TO_158
from .changelog_versions_1_8_145_to_150 import \
    VERSIONS_1_8_145_TO_150
from .changelog_versions_1_8_127_to_144 import \
    VERSIONS_1_8_127_TO_144
from .changelog_versions_1_8_116_to_126 import VERSIONS_1_8_116_TO_126
from .changelog_versions_1_8_106_to_1_8_115 import \
    VERSIONS_1_8_106_TO_1_8_115
from .changelog_versions_1_8_96_to_1_8_105 import VERSIONS_1_8_96_TO_1_8_105
from .changelog_versions_1_8_86_to_1_8_95 import VERSIONS_1_8_86_TO_1_8_95
from .changelog_versions_1_8_76_to_1_8_85 import VERSIONS_1_8_76_TO_1_8_85
from .changelog_versions_1_8_67_to_1_8_75 import VERSIONS_1_8_67_TO_1_8_75
from .changelog_versions_1_8_59_to_1_8_66 import VERSIONS_1_8_59_TO_1_8_66
from .changelog_versions_1_8_40_to_1_8_58 import VERSIONS_1_8_40_TO_1_8_58
from .changelog_versions_1_8_33_to_1_8_39 import VERSIONS_1_8_33_TO_1_8_39
from .changelog_versions_1_8_0_to_1_8_4 import VERSIONS_1_8_0_TO_1_8_4
from .changelog_versions_1_8_10_to_1_8_13 import VERSIONS_1_8_10_TO_1_8_13
from .changelog_versions_1_8_14_to_1_8_16 import VERSIONS_1_8_14_TO_1_8_16
from .changelog_versions_1_8_17_to_1_8_18 import VERSIONS_1_8_17_TO_1_8_18
from .changelog_versions_1_8_19_to_1_8_24 import VERSIONS_1_8_19_TO_1_8_24
from .changelog_versions_1_8_25_to_1_8_32 import VERSIONS_1_8_25_TO_1_8_32
from .changelog_versions_1_8_5_to_1_8_9 import VERSIONS_1_8_5_TO_1_8_9

VERSIONS: Final[list[ChangelogVersion]] = (VERSIONS_1_9
                                           + VERSIONS_1_8
                                           + VERSIONS_1_8_160_TO_167
                                           + VERSIONS_1_8_152_TO_158
                                           + VERSIONS_1_8_145_TO_150
                                           + VERSIONS_1_8_127_TO_144
                                           + VERSIONS_1_8_116_TO_126
                                           + VERSIONS_1_8_106_TO_1_8_115
                                           + VERSIONS_1_8_96_TO_1_8_105
                                           + VERSIONS_1_8_86_TO_1_8_95
                                           + VERSIONS_1_8_76_TO_1_8_85
                                           + VERSIONS_1_8_67_TO_1_8_75
                                           + VERSIONS_1_8_59_TO_1_8_66
                                           + VERSIONS_1_8_40_TO_1_8_58
                                           + VERSIONS_1_8_33_TO_1_8_39
                                           + VERSIONS_1_8_25_TO_1_8_32
                                           + VERSIONS_1_8_19_TO_1_8_24
                                           + VERSIONS_1_8_17_TO_1_8_18
                                           + VERSIONS_1_8_14_TO_1_8_16
                                           + VERSIONS_1_8_10_TO_1_8_13
                                           + VERSIONS_1_8_5_TO_1_8_9
                                           + VERSIONS_1_8_0_TO_1_8_4
                                           + VERSIONS_1_7
                                           + VERSIONS_1_4_TO_1_6
                                           + VERSIONS_1_0_TO_1_3)


def entries() -> list[ChangelogVersion]:
    """全部版本, 新→老。"""
    return VERSIONS
