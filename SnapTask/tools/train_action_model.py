"""Regenerate the bundled action model from synthetic notices (no dependencies)."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from action_model import CLASSES, MODEL_PATH, features, probabilities

# Authored, fictional examples. Training families include both direct instructions
# and announcement wording that uses similar words without requiring action.
EXAMPLES = {
'N': '''
The handout will be posted on Tuesday.
The timetable will be published later this month.
The practice questions are available now.
The photos from the event are available on the website.
Friday's class is cancelled.
The career session will take place next month.
The next meeting location will be announced later.
The staff will collect the paper forms next week.
The tutor will process your application automatically.
The meeting has been postponed.
The link is for your information only.
No action is required.
No need to upload anything.
Please do not register a second time.
You don't need to attend the session.
Members who have already applied do not need to sign up again.
The department will submit the list on your behalf.
The organizer will share the recording once it is ready.
The lecturer will bring the equipment.
We have received your submission.
Your registration was successfully completed.
The registration period is now closed.
Applications open next month.
The venue details are below.
There will be routine network maintenance on Saturday.
Campus notice
Project workshop
Professor's office hours
Submit button disabled while the site is offline
本周四公布答案及评分标准
活动图片已经上传到网站
周日系统将暂停服务以作维护
助教会把资料发给大家
课程将发布复习资料
报名现已结束
下学期开始接受报名
学校会替同学提交名单
请勿重复报名
这次无需提交报告
不用参加本场活动
课室暂时关闭，下次开放时间另行通知
你的报名已确认
文件已收到，不用回复
暂不需要准备任何材料
课程公告
项目研讨会
组会取消
下周举行职业分享会，具体时间待定
公开讲座将于周三举行
具体地点另行通知
老师会收集填写好的表格
助教將於週三收齊習作
講義已經上傳，可以自行查閱
本週校方將公佈結果
週末維護期間借閱服務暫停
申請已截止
不用出席
毋須交回表格
''',
'R': '''
Registration deadline: February 8, 2027
RSVP by Thursday to confirm your spot.
Apply using the link below.
Sign up for a presentation slot.
Reserve your seat through the student portal.
Register for the workshop before Monday.
Enroll in the workshop by noon on Friday.
Confirm your place by filling out the booking form.
Participants must complete their registration this week.
Registration closes this weekend.
Please fill out the registration form before Thursday.
Please book a place on the campus tour.
Fill in the sign-up form to reserve a place.
申請截止：2027年3月20日
报名截止：下周四
请先登记参加活动
请报名参加 Python 工作坊
有意参与的同学请填表报名
填妥报名表留位
请在星期二前预约参观时段
請於本星期內完成登記
請使用下方連結報名
講座報名請於晚上前完成
请申请奖学金
''',
'S': '''
Upload your final report through the course portal.
Turn in your presentation by Thursday night.
Submit a draft proposal before the stated deadline.
Please submit your signed form before the end of term.
All students must hand in a copy of their poster.
Submission deadline: March 20, 2027.
Send your draft to the teaching assistant.
Attach your slides to the online form by Monday.
Email the completed worksheet to the class tutor.
Return the completed declaration form before noon.
Hand your essay in at the department office.
Students must turn in their homework by Friday.
请在下周五前提交个人报告
请上传录音给课程助教
在星期二前递交电子版
把完成的习题交给助教
下周二中午前交申请材料
请把 PDF 发到课程邮箱
截稿前须提交研究摘要
每组需附上演示文稿
提交截止：2027年3月22日
把签妥的表格交回来
請在週四下課前繳交習作
請把簡報上傳到系統
入選者須遞交短片
遲交的同學要補交習作
缺席的同學須補交功課
請在指定日期前交回補做的作業
''',
'A': '''
Attend the workshop on Thursday.
Join the class meeting using the link below.
Please come to Room 206 at 15:00 for the rehearsal.
Go to the school hall for the briefing.
All participants must be present for the safety induction.
See you in the main library for the orientation.
The lab starts at 9:30; check in when you arrive.
Meet your tutor by the library entrance.
Log in to the live webinar at 10:00.
Arrive at Lecture Hall 3 at 13:45.
请到教学楼出席期末说明会
请参加项目讨论
周二到会议室参加分组交流
同学需出席安全培训
明天请到图书馆集合
请准时签到参加工作坊
请提前到达考场
请于周日登陆线上会议
请来教室参加期末答疑
請到資訊樓參加迎新會
請準時出席講座
請記住集合時間
''',
'T': '''
Bring your student ID to class.
Remember to take a calculator.
Please reply to confirm you received this.
Please respond to the survey by Friday.
Respond to the class poll.
Read the instructions before class.
Review the discussion notes before next week.
Prepare two questions to ask the guest.
Complete the feedback survey.
Pay the printing fee by Monday.
Check your timetable for room changes.
Please sign the consent sheet.
Pick up your student card from the office.
Collect the entry badge at the reception desk.
Save a copy for your own records.
Keep a copy of the form for your records.
Keep your receipt for reference.
Do not forget to bring your identification.
请带上计算器
记得带证件
携带笔记本电脑
请提前阅读指定文章
请完成课前问卷
请于周一晚完成问卷
请于指定时间完成网上问卷
請先填寫回饋問卷
请确认收到后回复
请在周一前缴费
准备两个要讨论的问题
到办公室领取学生证
请打开邮箱确认是否收到邀请
记得打印讲义
请核对成绩单
領取物資時須攜帶學生證
入場時請攜帶證件
考試當天請攜帶身份證及應考物品
请携带护照或学生证
記得帶雨傘
請先閱讀指引
準備兩道面試問題
請保留收據以便核對
''',
}

# Vary objects for generalization without relying on one learned template.
MORE = {
    'N': ('will be posted later', 'has been cancelled', 'is finished', 'is available now'),
    'R': ('Register for', 'Book a place for', 'Remember to sign up for', 'Please RSVP to'),
    'S': ('Submit', 'Please upload', 'Remember to send in', 'You must hand in'),
    'A': ('Attend', 'Please join', 'Arrive early for', 'You will need to attend'),
    'T': ('Bring', 'Please prepare', 'Remember to check', 'Take a look at'),
}
OBJECTS = {
    'N': ('The assessment', 'The final presentation', 'The briefing'),
    'R': ('the career talk', 'the seminar', 'a lab session'),
    'S': ('your project proposal', 'the application materials', 'the portfolio'),
    'A': ('the policy seminar', 'the research discussion', 'the team meeting'),
    'T': ('a pen', 'your equipment', 'the handout'),
}


def train():
    records = [(label, text) for label, group in EXAMPLES.items() for text in group.strip().splitlines()]
    for label in CLASSES:
        for phrase in MORE[label]:
            for noun in OBJECTS[label]:
                records.append((label, (noun+' '+phrase) if label=='N' else (phrase+' '+noun)))
    freq = Counter(word for _, row in records for word in features(row))
    vocab = {word: [0.0]*len(CLASSES) for word, n in sorted(freq.items()) if n >= 2 or word.startswith(('w:', 'z:'))}
    rows = [(CLASSES.index(label), sorted(features(row) & vocab.keys())) for label, row in records]
    rng = random.Random(2026)
    # Sparse stochastic gradient descent for multinomial logistic regression.
    for epoch in range(73):
        rng.shuffle(rows)
        rate = 0.20 / (1 + epoch * 0.04)
        for label, words in rows:
            weight = [vocab[w] for w in words]
            p = probabilities([sum(v[i] for v in weight) for i in range(len(CLASSES))])
            for vector in weight:
                for i, prob in enumerate(p):
                    vector[i] += rate * ((i == label) - prob - 0.006 * vector[i])
    output = {word: [round(w*100) for w in weights] for word, weights in vocab.items()
              if max(map(abs, weights)) >= 0.035}
    return {'version': 1, 'classes': CLASSES, 'training_examples': len(records), 'weights': output}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=MODEL_PATH)
    args = parser.parse_args()
    model = train()
    args.output.write_text(json.dumps(model, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
    print(f"{model['training_examples']} examples; {len(model['weights'])} features; {args.output.stat().st_size} bytes")
