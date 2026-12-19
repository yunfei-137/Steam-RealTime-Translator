"""In-memory, numeric-only session snapshots. No arbitrary window/error strings."""
from collections import deque
from time import perf_counter

STATES = {
    "sign":"等待招牌完整",
    "idle":"等待开始", "wait":"等待前台", "hidden":"已最小化或隐藏",
    "outside":"超出屏幕", "covered":"其他窗口遮挡", "tool":"面板遮挡",
    "full_cover":"整区被上层窗口覆盖",
    "capture":"准备采集", "black":"黑帧", "ocr":"正在识别", "empty":"未读到英文",
    "filtered":"仅有数字或短标记", "stable":"等待文字稳定", "translate":"翻译中",
    "live":"图层已提交", "layout":"缺少排版空间", "failed":"翻译未完成",
    "invalid":"目标失效", "pause":"已暂停", "moved":"窗口变化，丢弃本帧",
    "error":"引擎或窗口异常", "probe":"单帧诊断", "test":"测试蒙版",
    "reset":"尺寸变化，清理旧层", "done":"诊断结束"
}


class Timeline:
    def __init__(self):
        self.events=deque(maxlen=480)
        self.frames=deque(maxlen=64)
        self.last_good=self.last_error=""
        self.since=perf_counter()
        self.state="idle"
        self.capture_ms=self.paint_ms=0
        self.area=""

    def prune(self,now):
        while self.events and now-self.events[0][0]>60:
            self.events.popleft()
        while self.frames and now-self.frames[0]>2:
            self.frames.popleft()

    def change(self,state,now):
        if state==self.state:
            return
        self.state=state
        self.events.append((now,STATES[state]))
        self.prune(now)
        if state in {"failed","invalid","layout","black","error","covered","full_cover","tool","outside"}:
            self.last_error=f"+{now-self.since:.1f}s  {STATES[state]}"

    def describe(self,p,n,now):
        self.prune(now)
        age="尚无" if p.last_frame is None else f"{max(0,now-p.last_frame):.1f} 秒前"
        fps=(len(self.frames)-1)/max(.001,self.frames[-1]-self.frames[0]) if len(self.frames)>1 else 0
        pending=sum(1 for t in p.live().values() if t.reading and not t.output and not t.failed)
        return (f"{STATES[self.state]}   ·   有效帧 {age}\n"
                f"采集 {p.frames} 帧   ·   {fps:.1f} 帧/秒"+("   ·   静帧复用" if p.reused else "")+
                f"\nOCR 提交 {p.ocr_count}   返回 {p.returned}   有效 {p.blocks} 块"
                f"\n短标记 {p.filtered}   过期 {p.discarded}   残缺招牌 {p.waiting_signs}   引号复核 {p.quote_checks}"
                f"\n翻译请求 {p.translation_count}   成功 {p.success}   缓存命中 {p.hits}"
                f"\n跨屏衔接 {p.flow.joins}   局部识别 {p.local_reads}   复核修正 {p.repairs}"
                f"\n词条 {p.direct}   待处理 {pending}   已译 {len(p.outputs())}   图层 {n}"
                f"\n最近耗时（毫秒）\n采集 {self.capture_ms:.0f}   识别 {p.ocr_ms:.0f}"
                f"   翻译 {p.translation_ms:.0f}   绘制 {self.paint_ms:.0f}")

    def report(self,p,n,now,limit=8):
        summary=self.describe(p,n,now)
        events="\n".join(f"+{t-self.since:5.1f}s    {label}" for t,label in list(self.events)[-limit:])
        from local_mt import backend
        from quality32 import counts
        return ("映词 v4.0    "+("全局" if p.global_mode else "手动")+"   "+self.area+"\n"+summary+
                f"\n{backend.label()}   增强采用 {backend.used} 超时/忙 {backend.late} 回退 {backend.fallbacks}"+
                f"\n备选 {counts['alternate']} 拒绝 {counts['rejected']} 重译 {counts['retry']} 补回 {counts['rescued']} 无结果 {counts['empty']}"+
                "\n\n最近一次前台采集\n"+(self.last_good or "尚无有效帧")+
                "\n\n最近异常   "+(self.last_error or "无")+
                "\n\n近 60 秒状态变化\n"+(events or "等待开始"))
