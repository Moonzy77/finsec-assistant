from argparse import ArgumentParser
from pathlib import Path
from finsec.synthetic.generator import GeneratorSpec,write_artifacts

def main():
    p=ArgumentParser(description='Генерация синтетических операций и отдельных предварительных меток');p.add_argument('--size',type=int,required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--csv',type=Path,required=True);p.add_argument('--evaluation-dir',type=Path,required=True);a=p.parse_args()
    write_artifacts(GeneratorSpec(a.size,a.seed),a.csv,a.evaluation_dir)
if __name__=='__main__':main()
