"""Trilingual (zh / en / ja) interactive lines for reactions, autonomy, clones, scenes, and PetWindow."""

from __future__ import annotations

from typing import Any

from app.i18n import get_language, resolve_language


def _code(lang: str | None = None) -> str:
    return resolve_language(lang) if lang is not None else get_language()


# ---------------------------------------------------------------------------
# PetWindow states and direct bubbles
# ---------------------------------------------------------------------------

PET_STATE_NAMES: dict[str, dict[str, str]] = {
    "zh": {
        "IDLE": "待机", "BLINK": "眨眨眼", "GLANCE": "四处看看", "THINKING": "发呆",
        "WALKING": "散步", "HAPPY": "开心", "HEAD_PAT": "被摸摸", "TALKING": "说话",
        "ANGRY": "生气", "POKE_REACT": "被戳", "TAIL_REACT": "尾巴被碰", "EATING": "吃东西",
        "SWEEPING": "扫地", "SLEEPING": "睡觉", "DRAGGING": "抓取中", "FALLING": "落下",
        "LANDING": "着陆", "DIZZY": "眩晕", "WORKING": "陪你干活", "CELEBRATE": "庆祝",
        "TIRED": "没精神", "STRETCH": "伸懒腰", "TRANSFORM": "变身中", "WAVE": "打招呼",
        "PERCH": "坐在窗口上", "CLIMBING": "爬窗户", "SULK": "闹别扭中", "WAITING_USER": "等你确认啦",
        "JUMP_UP": "起跳", "PET_PURR": "享受摸头", "PERCH_SLEEP": "窗口打盹", "DOCK_SLEEP": "贴边打盹",
        "REFUSE_FOOD": "拒绝投喂",
        "_dock_peek": "探头看你", "_dock_hide": "贴边藏身", "_sulk": "闹别扭中",
        "_cond_tired": "有点困", "_cond_annoyed": "闹脾气", "_cond_restless": "想走走",
        "_cond_cheerful": "心情很好", "_cond_affectionate": "很亲近", "_cond_steady": "待机",
    },
    "en": {
        "IDLE": "Idle", "BLINK": "Blinking", "GLANCE": "Looking around", "THINKING": "Daydreaming",
        "WALKING": "Strolling", "HAPPY": "Happy", "HEAD_PAT": "Head-pat", "TALKING": "Chatting",
        "ANGRY": "Grumpy", "POKE_REACT": "Poked", "TAIL_REACT": "Tail touched", "EATING": "Eating",
        "SWEEPING": "Sweeping", "SLEEPING": "Sleeping", "DRAGGING": "Carried", "FALLING": "Falling",
        "LANDING": "Landing", "DIZZY": "Dizzy", "WORKING": "Coding buddy", "CELEBRATE": "Celebrating",
        "TIRED": "Sleepy", "STRETCH": "Stretching", "TRANSFORM": "Switching", "WAVE": "Waving",
        "PERCH": "Perched", "CLIMBING": "Climbing", "SULK": "Sulking", "WAITING_USER": "Waiting for you",
        "JUMP_UP": "Jumping", "PET_PURR": "Purring", "PERCH_SLEEP": "Window nap", "DOCK_SLEEP": "Edge nap",
        "REFUSE_FOOD": "Refused food",
        "_dock_peek": "Peeking", "_dock_hide": "Edge-docked", "_sulk": "Sulking",
        "_cond_tired": "Sleepy", "_cond_annoyed": "Grumpy", "_cond_restless": "Restless",
        "_cond_cheerful": "Cheerful", "_cond_affectionate": "Affectionate", "_cond_steady": "Idle",
    },
    "ja": {
        "IDLE": "待機中", "BLINK": "まばたき", "GLANCE": "きょろきょろ", "THINKING": "ぼーっと中",
        "WALKING": "お散歩", "HAPPY": "ごきげん", "HEAD_PAT": "なでなで", "TALKING": "おしゃべり",
        "ANGRY": "ぷんぷん", "POKE_REACT": "つんつん", "TAIL_REACT": "しっぽ反応", "EATING": "もぐもぐ",
        "SWEEPING": "お掃除", "SLEEPING": "すやすや", "DRAGGING": "もちあげ中", "FALLING": "落下中",
        "LANDING": "着地", "DIZZY": "くらくら", "WORKING": "作業お供中", "CELEBRATE": "お祝い",
        "TIRED": "ねむそう", "STRETCH": "のび〜", "TRANSFORM": "変身中", "WAVE": "てふり",
        "PERCH": "窓に腰掛け", "CLIMBING": "窓登り中", "SULK": "すね中", "WAITING_USER": "確認待ちだよ",
        "JUMP_UP": "ジャンプ", "PET_PURR": "ごろごろ", "PERCH_SLEEP": "窓辺でお昼寝", "DOCK_SLEEP": "端っこ居眠り",
        "REFUSE_FOOD": "いやいや",
        "_dock_peek": "ひょっこり覗き見", "_dock_hide": "端っこ隠れ中", "_sulk": "すね中",
        "_cond_tired": "ちょっと眠い", "_cond_annoyed": "ご機嫌ななめ", "_cond_restless": "歩きたい",
        "_cond_cheerful": "ごきげん", "_cond_affectionate": "なかよし", "_cond_steady": "待機中",
    },
}

WINDOW_MESSAGES: dict[str, dict[str, str]] = {
    "zh": {
        "dizzy_shake": "等等……头有点晕，让我站稳一下。",
        "forgive_pat_1": "……好了，这次就原谅你了。",
        "forgive_pat_2": "真拿你没办法。以后轻一点哦。",
        "still_sulking": "我还没消气呢，请稍微等一下。",
        "sulk_start": "……我真的有些生气了。先让我安静一会儿吧。",
        "forgive_gentle": "嗯，已经没事了。谢谢你。",
        "awareness_on": "本地环境感知已开启。",
        "awareness_off": "本地环境感知已暂停。",
        "recall_done": "嗯，回到主屏幕了。",
        "dock_hide": "我先在屏幕边上待一会儿，鼠标靠近时再出来。",
        "passthrough_on": "暂时不会挡住鼠标了。要恢复的话，在托盘里切换就好。",
        "autostart_on": "以后开机时也会见到我了。",
        "autostart_off": "已经取消开机自启了。需要时再叫我吧。",
        "follow_model_on": "接下来会跟着当前模型换装哦。",
        "need_surfaces": "窗口落脚功能已经关闭了。可以拖到屏幕边缘让我待着。",
        "no_climb_win": "这里似乎没有合适的落脚位置。",
        "form_announce_fallback": "现在是 {name}。{tagline}",
        "tray_awareness": "暂停/启用环境感知",
        "privacy_title": "本地隐私规则",
        "privacy_body": (
            "环境感知只在本机读取前台进程名、窗口标题、空闲时长和全屏状态。\n\n"
            "开启“窗口落脚”时，只额外读取前台窗口句柄和外框位置，用来判断顶部落点与随动；不会读取窗口内容。\n\n"
            "密码管理器、支付/银行、远程桌面、聊天和邮件应用，以及无痕窗口默认不保留标题，也不会触发台词。"
            "\n\n不会截图、不会读取浏览历史、不会把感知数据发送到网络。"
        ),
    },
    "en": {
        "dizzy_shake": "Whoa, stop shaking me! Everything's spinning…",
        "forgive_pat_1": "Hmph… head pats mean you're forgiven~",
        "forgive_pat_2": "Hmph… okay, I'll forgive you for that head pat~",
        "still_sulking": "Hmph, still pouting… pat my head to make up!",
        "sulk_start": "Puff! Not talking to you until you pat my head!",
        "forgive_gentle": "Mmh… since you patted so gently, I forgive you~",
        "awareness_on": "Local context awareness enabled.",
        "awareness_off": "Local context awareness paused.",
        "recall_done": "Back on the main display~",
        "dock_hide": "Tucking into the screen edge—hover over me whenever you want!",
        "passthrough_on": "Click-through enabled! Right-click the tray icon to undo.",
        "autostart_on": "Autostart enabled—see you next boot!",
        "autostart_off": "Autostart disabled.",
        "follow_model_on": "I'll switch forms automatically to match Antigravity's model!",
        "need_surfaces": "Turn on 'Win Perch' in More Settings first to climb windows~",
        "no_climb_win": "No climbable window within reach right now~",
        "form_announce_fallback": "{name} form! {tagline}.",
        "tray_awareness": "Toggle Local Awareness",
        "privacy_title": "Local Privacy Rules",
        "privacy_body": (
            "Context awareness reads only the foreground process name, window title, idle time, and fullscreen state locally.\n\n"
            "When 'Win Perch' is enabled, it reads window bounds solely for landing & following—never window contents.\n\n"
            "Password managers, banking, remote desktop, chat/mail, and incognito windows never keep titles or trigger lines.\n\n"
            "No screenshots, no browsing history, and zero network uploads."
        ),
    },
    "ja": {
        "dizzy_shake": "うわっ揺らさないで、目が回っちゃう……",
        "forgive_pat_1": "ふんっ……頭なでてくれたから許してあげる〜",
        "forgive_pat_2": "ふんっ……まあ、なでてくれたし許してあげよっかな〜",
        "still_sulking": "ぷん、まだすねてるもん……頭なでて機嫌とって？",
        "sulk_start": "ぷんぷん！もう知らないっ、なでなでするまで許さない！",
        "forgive_gentle": "んぅ……そんな優しくなでられたら許しちゃうよ〜",
        "awareness_on": "ローカル画面認識をオンにしました。",
        "awareness_off": "ローカル画面認識を一時停止しました。",
        "recall_done": "メイン画面に戻ってきたよ〜",
        "dock_hide": "画面の端に隠れて覗いてるね、カーソルを近づけてね〜",
        "passthrough_on": "クリック透過オン！トレイアイコンの右クリックで解除できます。",
        "autostart_on": "自動起動をオンにしたよ、また明日ね！",
        "autostart_off": "自動起動をオフにしました。",
        "follow_model_on": "Antigravity のモデルに合わせて自動で変身するね！",
        "need_surfaces": "「詳細設定」で「窓上着地」をオンにすると登れるよ〜",
        "no_climb_win": "近くに登れるウィンドウがないみたい…",
        "form_announce_fallback": "{name} フォーム！{tagline}。",
        "tray_awareness": "画面認識の一時停止／再開",
        "privacy_title": "ローカルプライバシールール",
        "privacy_body": (
            "画面認識はローカルのみで前面プロセス名・ウィンドウ名・放置時間・全画面状態を読み取ります。\n\n"
            "「窓上着地」有効時は着地と追従のためウィンドウ枠座標のみ参照し、中身は一切読み取りません。\n\n"
            "パスワード管理・金融・リモートデスクトップ・チャット/メール・シークレットウィンドウではタイトルを保持せずセリフも発火しません。\n\n"
            "スクリーンショット・閲覧履歴の収集や外部送信は一切行いません。"
        ),
    },
}


def win_msg(key: str, *, lang: str | None = None, **kwargs: Any) -> str:
    code = _code(lang)
    text = WINDOW_MESSAGES.get(code, WINDOW_MESSAGES["zh"]).get(key) or WINDOW_MESSAGES["zh"].get(key, key)
    return text.format(**kwargs) if kwargs else text


def pet_state_name(key: str, *, lang: str | None = None) -> str:
    code = _code(lang)
    table = PET_STATE_NAMES.get(code, PET_STATE_NAMES["zh"])
    return table.get(key) or PET_STATE_NAMES["zh"].get(key, key)


# ---------------------------------------------------------------------------
# Reactions (TOOL_STATUS_NAMES, LINES, festivals & time-of-day greetings)
# ---------------------------------------------------------------------------

REACTION_TOOL_STATUS: dict[str, dict[str, str]] = {
    "en": {
        "reading": "Reading code",
        "writing": "Writing code",
        "running": "Watching terminal",
        "searching": "Searching docs",
        "drawing": "Watching design",
        "delegating": "Leading subagents",
        "asking": "Waiting for you",
    },
    "ja": {
        "reading": "コード読解中",
        "writing": "コーディング並走",
        "running": "コマンド監視中",
        "searching": "一緒にリサーチ",
        "drawing": "お絵かき見学中",
        "delegating": "サブエージェントに依頼中",
        "asking": "確認待ちだよ",
    },
}

REACTION_LINES: dict[str, dict[str, tuple[str, ...]]] = {
    "en": {
        "started": ("Antigravity started running—I'll keep an eye on tokens!", "New inference turn taking off!", "Model is thinking; I'm counting tok/s for you."),
        "finished": ("Turn complete! {total} tokens this turn.", "Reply wrapped up~ {total} tokens this turn.", "Touchdown! {total} tokens this turn, avg {rate} tok/s."),
        "turn_error": ("Oops, that turn hit an error—let's debug it together.", "Bumped into an error… don't worry, I've got your back!"),
        "waiting": ("Psst! Antigravity is waiting for your confirmation!", "There's a prompt waiting for your reply over there~"),
        "subagent_start": ("A subagent is helping out.", "One subagent has started working."),
        "subagent_many": ("{count} subagents are working in parallel.", "There are {count} subagents at work now."),
        "fast": ("Whoa, {rate} tok/s! Antigravity warp speed!", "{rate} tok/s—faster than the wind!"),
        "quota_low": ("Only {quota}% quota left—pace it gently~", "Heads up: {quota}% model quota remaining."),
        "quota_critical": ("Quota almost empty ({quota}%) — {reset}.", "Only {quota}% quota left! {reset}"),
        "quota_reset_soon": ("Snack restock incoming! Quota {reset}~", "Hang tight—quota {reset}, almost back to full!"),
        "quota_refilled": ("Quota refilled ({quota}%)! Full energy restored~", "Yay! Quota is back up to {quota}%!"),
        "context_high": ("Context is at {ctx}%—might be time for a fresh chat.", "Context window hit {ctx}%; getting a little cramped in here!"),
        "form": ("Detected {model}—switching to {form} form!", "{model} online—{form} form ready!"),
        "offline": ("Looks like Antigravity isn't open—I'll chill on my own for now.",),
        "update": ("New version v{version} is out on GitHub—one-click update in the sidebar~",),
        "update_commit": ("New commit ({sha}) on GitHub main—pull it anytime from the sidebar~",),
    },
    "ja": {
        "started": ("Antigravity 動き出したね！横でトークン見守ってるよ。", "新しい推論ターン、離陸〜！", "モデル思考中、tok/s を数えておくね。"),
        "finished": ("ターン完了！今回 {total} tokens だよ。", "おつかれさま〜このターン {total} tokens。", "着地成功！今回 {total} tokens、平均 {rate} tok/s だよ。"),
        "turn_error": ("あわわ、今エラーで止まっちゃった…一緒にログ見よう。", "ちょっと転んじゃったみたい…大丈夫、一緒に直そっ！"),
        "waiting": ("ねえねえ、Antigravity が確認待ちで止まってるよ！", "あっちで確認ポップアップか質問が待ってるみたい〜"),
        "subagent_start": ("サブエージェントが作業を始めたよ。", "サブエージェントがひとつ動き始めたね。"),
        "subagent_many": ("{count} 件のサブエージェントが並行して作業中だよ。", "今はサブエージェントが {count} 件動いているね。"),
        "fast": ("はやっ！{rate} tok/s、反重力ブースト中〜", "{rate} tok/s、風より速いよ！"),
        "quota_low": ("クォータ残り {quota}% だよ、大事に使おうね。", "お知らせ：現在のモデル残量は {quota}% です。"),
        "quota_critical": ("クォータ残りわずか（{quota}%）、{reset}。", "残量あと {quota}%！{reset}"),
        "quota_reset_soon": ("もうすぐ回復！クォータ {reset}〜", "あと少し、{reset} で全回復だよ！"),
        "quota_refilled": ("クォータ満タン回復（{quota}%）！元気全開〜", "やった！残量 {quota}% まで戻ったよ！"),
        "context_high": ("コンテキスト {ctx}% 到達、新しいチャットにしてもいいかも。", "コンテキスト窓 {ctx}% だよ、ちょっとぎゅうぎゅうかも。"),
        "form": ("{model} を検知、{form} フォームへチェンジ！", "{model} 稼働中、{form} フォーム出番だよ。"),
        "offline": ("Antigravity まだ開いてないみたい、ちょっと一人で遊んでるね。",),
        "update": ("GitHub に新バージョン v{version} が届いてるよ、サイドバーから更新できるよ〜",),
        "update_commit": ("GitHub main に新コミット（{sha}）あり！サイドバーからワンクリック更新できるよ〜",),
    },
}

GREETING_LINES: dict[str, dict[str, str]] = {
    "en": {
        "fest_newyear": "Happy New Year! Fresh code and zero bugs ahead~",
        "fest_national": "Happy holiday! Don't forget to take a real break too~",
        "fest_halloween": "Trick or fish snacks! Happy Halloween~",
        "fest_christmas": "Merry Christmas! Here's a warm festive gift for you~",
        "fest_spring": "Happy Lunar New Year! Wishing you clean builds and green tests~",
        "fest_lantern": "Happy Lantern Festival! Enjoy a sweet treat before coding~",
        "fest_dragonboat": "Happy Dragon Boat Festival! Take a breather and enjoy~",
        "fest_midautumn": "Happy Mid-Autumn Festival! Look at the bright moon and rest early~",
        "late_night": "It's past midnight—get some sleep and pick up fresh tomorrow~",
        "morning": "Good morning! Ready to crush today's tasks together~",
        "noon": "Good noon! Remember to grab lunch and recharge!",
        "afternoon": "Good afternoon~ Brew some tea or coffee and stay in flow!",
        "evening": "Good evening! Great work today—I'll keep you company tonight too.",
        "night": "Getting late—rest your eyes and wrap up soon, okay?",
    },
    "ja": {
        "fest_newyear": "あけましておめでとう！新年もバグゼロでいこうね〜",
        "fest_national": "祝日おめでとう！お休みもしっかりリフレッシュしてね〜",
        "fest_halloween": "小魚くれなきゃいたずらするよっ！ハッピーハロウィン〜",
        "fest_christmas": "メリークリスマス！あったかいプレゼントをどうぞ〜",
        "fest_spring": "春節おめでとう！今年も一発ビルド成功しますように〜",
        "fest_lantern": "元宵節おめでとう！甘いお団子食べてからコード書こっ〜",
        "fest_dragonboat": "端午節おめでとう！ちまき食べてパワーチャージしよ〜",
        "fest_midautumn": "中秋の名月だね！今夜は月が丸いから早めに休もうね〜",
        "late_night": "もう深夜だよ〜そろそろ寝て、明日また続きをやろうね！",
        "morning": "おはよう！今日も一緒にタスクをサクサク片付けよ〜",
        "noon": "こんにちは！お昼ごはんちゃんと食べてね！",
        "afternoon": "お疲れさま〜お茶かコーヒー淹れて集中モードいこっ！",
        "evening": "こんばんは！今日も一日おつかれさま、夜もそばにいるよ。",
        "night": "夜更けだね、目を労わってキリのいいところで休もうね。",
    },
}

AUTONOMY_LINES: dict[str, dict[str, tuple[str, ...]]] = {
    "en": {
        "hop": ("Hopping onto the Antigravity window to watch!", "Jumping up top to cheer the model on~"),
        "wake": ("Hmm? Work time? I'm awake!", "Antigravity's moving—I'm up too!"),
        "nap": ("Antigravity's been quiet for a while… time for a catnap.", "Nobody's coding… guess I'll curl up for a nap."),
        "tired": ("Quota's down to {quota}%, feeling a bit sleepy……", "Yawn—{quota}% quota left, let's save energy."),
        "recharged": ("Quota's back to full—full power ahead!", "Full recharge! Quota just reset!"),
        "stretch": ("You've been at it for {minutes} minutes—stand up and stretch~", "{minutes} minutes straight! Grab a sip of water?"),
        "greet": ("Antigravity's online! What are we building today?", "Spotted Antigravity—ready to code alongside you!"),
    },
    "ja": {
        "hop": ("Antigravity ウィンドウの上から見守るね！", "よいしょっ、上から応援してるよ〜"),
        "wake": ("んっ？作業開始？起きたよ！", "Antigravity が動いたね、私も起きる〜"),
        "nap": ("しばらく静かだし、ちょっとお昼寝しちゃお…", "誰もコード書いてないみたい……すやすや。"),
        "tired": ("クォータあと {quota}% かぁ、ちょっと眠いかも……", "ふぁあ……残量 {quota}%、節約していこ。"),
        "recharged": ("クォータ満タン回復！思いっきり使えるよ〜", "全回復っ！クォータがリセットされたよ！"),
        "stretch": ("もう {minutes} 分ぶっ通しだよ、立ち上がって伸びしよ〜", "{minutes} 分連続作業中！お水一口飲んで休もう？"),
        "greet": ("Antigravity 起動したね！今日は何を作るの？", "Antigravity 発見！いつでも並走準備OKだよ〜"),
    },
}
