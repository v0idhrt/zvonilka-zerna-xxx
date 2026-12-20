import { HugeiconsIcon, type HugeiconsIconProps, type IconSvgElement } from "@hugeicons/react";
import ArrowDown01Svg from "@hugeicons/core-free-icons/ArrowDown01Icon";
import ArrowUp01Svg from "@hugeicons/core-free-icons/ArrowUp01Icon";
import ArrowLeft01Svg from "@hugeicons/core-free-icons/ArrowLeft01Icon";
import ArrowRight01Svg from "@hugeicons/core-free-icons/ArrowRight01Icon";
import ArrowRight02Svg from "@hugeicons/core-free-icons/ArrowRight02Icon";
import ArrowUp02Svg from "@hugeicons/core-free-icons/ArrowUp02Icon";
import ArrowDown02Svg from "@hugeicons/core-free-icons/ArrowDown02Icon";
import ArrowUpRight01Svg from "@hugeicons/core-free-icons/ArrowUpRight01Icon";
import Tick02Svg from "@hugeicons/core-free-icons/Tick02Icon";
import TickDouble02Svg from "@hugeicons/core-free-icons/TickDouble02Icon";
import Cancel01Svg from "@hugeicons/core-free-icons/Cancel01Icon";
import Add01Svg from "@hugeicons/core-free-icons/Add01Icon";
import MinusSignSvg from "@hugeicons/core-free-icons/MinusSignIcon";
import MoreHorizontalSvg from "@hugeicons/core-free-icons/MoreHorizontalIcon";
import Search01Svg from "@hugeicons/core-free-icons/Search01Icon";
import FilterHorizontalSvg from "@hugeicons/core-free-icons/FilterHorizontalIcon";
import LayoutThreeColumnSvg from "@hugeicons/core-free-icons/LayoutThreeColumnIcon";
import PanelLeftSvg from "@hugeicons/core-free-icons/PanelLeftIcon";
import UserGroupSvg from "@hugeicons/core-free-icons/UserGroupIcon";
import HistorySvg from "@hugeicons/core-free-icons/HistoryIcon";
import CallingSvg from "@hugeicons/core-free-icons/CallingIcon";
import CallOutgoing01Svg from "@hugeicons/core-free-icons/CallOutgoing01Icon";
import CallEnd01Svg from "@hugeicons/core-free-icons/CallEnd01Icon";
import HeadphonesSvg from "@hugeicons/core-free-icons/HeadphonesIcon";
import AudioWave01Svg from "@hugeicons/core-free-icons/AudioWave01Icon";
import RadioTowerSvg from "@hugeicons/core-free-icons/RadioTowerIcon";
import ListOrderedSvg from "@hugeicons/core-free-icons/ListOrderedIcon";
import Moon02Svg from "@hugeicons/core-free-icons/Moon02Icon";
import Sun01Svg from "@hugeicons/core-free-icons/Sun01Icon";
import PlaySvg from "@hugeicons/core-free-icons/PlayIcon";
import PauseSvg from "@hugeicons/core-free-icons/PauseIcon";
import StopSvg from "@hugeicons/core-free-icons/StopIcon";
import InboxSvg from "@hugeicons/core-free-icons/InboxIcon";
import CalendarClockSvg from "@hugeicons/core-free-icons/CalendarClockIcon";
import Calendar03Svg from "@hugeicons/core-free-icons/Calendar03Icon";
import NoteEditSvg from "@hugeicons/core-free-icons/NoteEditIcon";
import PencilEdit02Svg from "@hugeicons/core-free-icons/PencilEdit02Icon";
import Archive02Svg from "@hugeicons/core-free-icons/Archive02Icon";
import Upload04Svg from "@hugeicons/core-free-icons/Upload04Icon";
import Download04Svg from "@hugeicons/core-free-icons/Download04Icon";
import Delete02Svg from "@hugeicons/core-free-icons/Delete02Icon";
import BubbleChatSvg from "@hugeicons/core-free-icons/BubbleChatIcon";
import GitBranchSvg from "@hugeicons/core-free-icons/GitBranchIcon";
import ClipboardListSvg from "@hugeicons/core-free-icons/ClipboardListIcon";
import BookOpen01Svg from "@hugeicons/core-free-icons/BookOpen01Icon";
import Plug01Svg from "@hugeicons/core-free-icons/Plug01Icon";
import UserSvg from "@hugeicons/core-free-icons/UserIcon";
import Flag01Svg from "@hugeicons/core-free-icons/Flag01Icon";
import BotSvg from "@hugeicons/core-free-icons/BotIcon";
import SentSvg from "@hugeicons/core-free-icons/SentIcon";
import SparklesSvg from "@hugeicons/core-free-icons/SparklesIcon";
import ChartIncreaseSvg from "@hugeicons/core-free-icons/ChartIncreaseIcon";
import ChartDecreaseSvg from "@hugeicons/core-free-icons/ChartDecreaseIcon";
import CheckmarkCircle02Svg from "@hugeicons/core-free-icons/CheckmarkCircle02Icon";
import CancelCircleSvg from "@hugeicons/core-free-icons/CancelCircleIcon";
import Alert02Svg from "@hugeicons/core-free-icons/Alert02Icon";
import InformationCircleSvg from "@hugeicons/core-free-icons/InformationCircleIcon";
import Loading03Svg from "@hugeicons/core-free-icons/Loading03Icon";
import Maximize01Svg from "@hugeicons/core-free-icons/Maximize01Icon";
import LockSvg from "@hugeicons/core-free-icons/LockIcon";
import LockOpenSvg from "@hugeicons/core-free-icons/LockOpenIcon";

// Import only the symbols used by Voice AI. Keep the same sizing and SVG
// props for shadcn slots, navigation, form controls and scenario nodes.
type IconProps = Omit<HugeiconsIconProps, "icon">;

function createIcon(icon: IconSvgElement) {
  return function Icon({ size = 20, strokeWidth = 1.75, ...props }: IconProps) {
    return (
      <HugeiconsIcon
        data-icon="hugeicons"
        aria-hidden="true"
        focusable="false"
        icon={icon}
        size={size}
        strokeWidth={strokeWidth}
        {...props}
      />
    );
  };
}

export type AppIcon = ReturnType<typeof createIcon>;

export const ChevronDown = /* @__PURE__ */ createIcon(ArrowDown01Svg);
export const ChevronUp = /* @__PURE__ */ createIcon(ArrowUp01Svg);
export const ChevronLeft = /* @__PURE__ */ createIcon(ArrowLeft01Svg);
export const ChevronRight = /* @__PURE__ */ createIcon(ArrowRight01Svg);
export const ArrowRight = /* @__PURE__ */ createIcon(ArrowRight02Svg);
export const ArrowUp = /* @__PURE__ */ createIcon(ArrowUp02Svg);
export const ArrowDown = /* @__PURE__ */ createIcon(ArrowDown02Svg);
export const ArrowUpRight = /* @__PURE__ */ createIcon(ArrowUpRight01Svg);
export const Check = /* @__PURE__ */ createIcon(Tick02Svg);
export const CheckCheck = /* @__PURE__ */ createIcon(TickDouble02Svg);
export const X = /* @__PURE__ */ createIcon(Cancel01Svg);
export const Plus = /* @__PURE__ */ createIcon(Add01Svg);
export const Minus = /* @__PURE__ */ createIcon(MinusSignSvg);
export const Ellipsis = /* @__PURE__ */ createIcon(MoreHorizontalSvg);
export const Search = /* @__PURE__ */ createIcon(Search01Svg);
export const SlidersHorizontal = /* @__PURE__ */ createIcon(FilterHorizontalSvg);
export const Columns3 = /* @__PURE__ */ createIcon(LayoutThreeColumnSvg);
export const PanelLeftIcon = /* @__PURE__ */ createIcon(PanelLeftSvg);
export const Users = /* @__PURE__ */ createIcon(UserGroupSvg);
export const History = /* @__PURE__ */ createIcon(HistorySvg);
export const PhoneCall = /* @__PURE__ */ createIcon(CallingSvg);
export const PhoneForwarded = /* @__PURE__ */ createIcon(CallOutgoing01Svg);
export const PhoneOff = /* @__PURE__ */ createIcon(CallEnd01Svg);
export const Headphones = /* @__PURE__ */ createIcon(HeadphonesSvg);
export const AudioLines = /* @__PURE__ */ createIcon(AudioWave01Svg);
export const RadioTower = /* @__PURE__ */ createIcon(RadioTowerSvg);
export const ListOrdered = /* @__PURE__ */ createIcon(ListOrderedSvg);
export const Moon = /* @__PURE__ */ createIcon(Moon02Svg);
export const Sun = /* @__PURE__ */ createIcon(Sun01Svg);
export const Play = /* @__PURE__ */ createIcon(PlaySvg);
export const Pause = /* @__PURE__ */ createIcon(PauseSvg);
export const Square = /* @__PURE__ */ createIcon(StopSvg);
export const Inbox = /* @__PURE__ */ createIcon(InboxSvg);
export const CalendarClock = /* @__PURE__ */ createIcon(CalendarClockSvg);
export const CalendarDays = /* @__PURE__ */ createIcon(Calendar03Svg);
export const NotebookPen = /* @__PURE__ */ createIcon(NoteEditSvg);
export const Pencil = /* @__PURE__ */ createIcon(PencilEdit02Svg);
export const Archive = /* @__PURE__ */ createIcon(Archive02Svg);
export const Upload = /* @__PURE__ */ createIcon(Upload04Svg);
export const Download = /* @__PURE__ */ createIcon(Download04Svg);
export const Trash2 = /* @__PURE__ */ createIcon(Delete02Svg);
export const MessageSquare = /* @__PURE__ */ createIcon(BubbleChatSvg);
export const GitBranch = /* @__PURE__ */ createIcon(GitBranchSvg);
export const ClipboardList = /* @__PURE__ */ createIcon(ClipboardListSvg);
export const BookOpen = /* @__PURE__ */ createIcon(BookOpen01Svg);
export const Plug = /* @__PURE__ */ createIcon(Plug01Svg);
export const UserRound = /* @__PURE__ */ createIcon(UserSvg);
export const Flag = /* @__PURE__ */ createIcon(Flag01Svg);
export const Bot = /* @__PURE__ */ createIcon(BotSvg);
export const Send = /* @__PURE__ */ createIcon(SentSvg);
export const Sparkles = /* @__PURE__ */ createIcon(SparklesSvg);
export const TrendingUp = /* @__PURE__ */ createIcon(ChartIncreaseSvg);
export const TrendingDown = /* @__PURE__ */ createIcon(ChartDecreaseSvg);
export const Success = /* @__PURE__ */ createIcon(CheckmarkCircle02Svg);
export const Failure = /* @__PURE__ */ createIcon(CancelCircleSvg);
export const Warning = /* @__PURE__ */ createIcon(Alert02Svg);
export const InfoIcon = /* @__PURE__ */ createIcon(InformationCircleSvg);
export const Loading = /* @__PURE__ */ createIcon(Loading03Svg);
export const FitView = /* @__PURE__ */ createIcon(Maximize01Svg);
export const Lock = /* @__PURE__ */ createIcon(LockSvg);
export const Unlock = /* @__PURE__ */ createIcon(LockOpenSvg);
export { X as XIcon };
