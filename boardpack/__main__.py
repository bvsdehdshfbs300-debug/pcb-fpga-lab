import argparse
from . import BoardError, build_package, load_package

def main():
    parser = argparse.ArgumentParser(description="构建或验证虚拟板卡包")
    sub = parser.add_subparsers(dest="action",required=True)
    build = sub.add_parser("build")
    build.add_argument("raw_dir")
    build.add_argument("output")
    check = sub.add_parser("check")
    check.add_argument("package")
    args = parser.parse_args()
    try:
        if args.action=="build":
            print(build_package(args.raw_dir,args.output)["batchId"])
        else:
            result = load_package(args.package)
            print(result["manifest"]["boardId"], result["manifest"]["revision"],len(result["board"]["components"]),"个坐标")
    except (BoardError,OSError,ValueError) as exc:
        parser.exit(2,f"{exc}\n")

if __name__=="__main__":
    main()
