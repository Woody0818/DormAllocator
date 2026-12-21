"""显式运行才生成示例；默认仅写templates/examples，不写data。"""
from pathlib import Path
import argparse
from tests.test_system import frame
from dorm.parsing import ROOT,config
from dorm.exporting import excel
def generate(folder=None):
    folder=Path(folder) if folder else ROOT/'templates'/'examples'
    if folder.resolve()==(ROOT/'data').resolve(): raise ValueError('为保护真实问卷，不允许将示例写入data')
    folder.mkdir(parents=True,exist_ok=True);df=frame(12)
    (folder/'空白问卷模板.xlsx').write_bytes(excel({'问卷':df.iloc[:0]}))
    (folder/'DEMO_虚构测试数据.xlsx').write_bytes(excel({'虚构问卷':df}))
    return folder
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output');args=parser.parse_args();print(generate(args.output))
