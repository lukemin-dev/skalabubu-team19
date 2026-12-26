// 사용법 안내. 화면 오른쪽 아래 "사용법" 버튼을 누르면 지금 보이는 부분을 하나씩 비추며 설명한다.
// 붙이는 법: web/index.html 에 <script src="/meeting/static/manual/manual.js" defer></script> 한 줄.
// 안내 창은 driver.js 1.14.0(MIT, vendor/ 안에 같이 둠)을 쓴다. 외부 주소를 부르지 않는다.
(() => {
  const here = new URL(".", document.currentScript.src).href;

  // 화면에 지금 보이는 것만 안내한다. 화면은 web/src 의 React 가 그리므로 class 이름으로 가리킨다.
  // 여기 적은 class 가 web/src 에 실제로 있는지는 tests/test_manual.py 가 본다.
  const STEPS = [
    // 00 로그인
    { element: ".login", title: "로그인",
      text: "네이버나 구글 계정으로 로그인합니다. 다음에 같은 계정으로 들어오면 내가 승인한 결정을 다시 볼 수 있습니다." },
    // 01 회의 목록
    { element: ".topbar .brand", title: "SKALabubu",
      text: "회의에서 나온 말이 지난 회의의 결정과 어긋나면 그 자리에서 알려 주는 서비스입니다." },
    { element: ".topbar .tools", title: "화면 색과 새 회의",
      text: "해 · 달 아이콘으로 밝은 화면과 어두운 화면을 바꿉니다. + 새 회의로 회의를 만듭니다." },
    { element: ".side .tree", title: "고객과 회의",
      text: "고객(프로젝트)을 누르면 그 고객의 회의가 펼쳐집니다. 고객마다 지난 결정이 달라서 같은 말을 해도 결과가 다릅니다." },
    { element: ".cal", title: "달력",
      text: "점이 찍힌 날에 회의가 있습니다." },
    { element: ".side-link[href='#/pricing']", title: "요금제 설계와 분석",
      text: "서비스를 운영하는 PM의 화면입니다. 가격과 한도를 바꾸면 권할 요금제와 한 달 손익이 다시 계산됩니다." },
    { element: ".side-foot", title: "요금제와 사용 시간",
      text: "지금 쓰는 요금제와 이번 달에 쓴 회의 시간입니다. 누르면 이용권 화면이 열립니다." },
    { element: ".wrap .rows", title: "회의 목록",
      text: "예정인 회의를 누르면 회의가 시작되고, 끝난 회의를 누르면 결과 보고서가 열립니다." },
    { element: ".sheet", title: "새 회의",
      text: "오늘 회의의 큰 주제를 넣으면 다룰 안건을 추천합니다. 고치거나 지운 뒤 회의를 시작합니다." },
    { element: ".pricing .sec", title: "요금제 고르기",
      text: "요금제를 하나 고르면 내용이 옆에 나옵니다. 아래에서 고객 조건과 우리 쪽 숫자를 바꿔 볼 수 있습니다." },
    { element: ".plans", title: "이용권",
      text: "무료, 팀, 회사 요금제를 나란히 봅니다. 지금 쓰는 요금제와 추천 요금제가 표시됩니다." },
    // 02 회의 중
    { element: ".live-info", title: "회의와 안건",
      text: "지금 회의의 이름과 안건입니다. 안건을 누르면 그 안건으로 넘어갑니다." },
    { element: ".who", title: "말하는 사람",
      text: "마이크를 켜고 번갈아 말하면 참석자 번호를 자동으로 붙입니다. 짧거나 구분하기 어려운 말은 화자 미확인으로 표시합니다." },
    { element: ".subs", title: "세부 안건",
      text: "다룬 세부 안건은 눌러서 표시합니다. 회의가 끝나면 보고서에 그대로 남습니다." },
    { element: ".chat", title: "회의 대화",
      text: "사람이 한 말은 왼쪽에, AI가 한 말은 오른쪽에 시간 순서로 쌓입니다." },
    { element: ".mic", title: "말로 넣기",
      text: "마이크를 켜면 말이 글로 바뀌어 대화에 올라갑니다. 마이크를 쓸 수 없으면 옆 칸에 직접 적으면 됩니다." },
    { element: ".live-bar .field", title: "직접 넣기",
      text: "회의에서 나온 말을 그대로 적고 Enter 를 누릅니다. 예: “정식 출시에서 구글을 빼죠”" },
    { element: ".ask", title: "AI가 끼어들 때",
      text: "지난 결정과 어긋나는 말이 나오면 이 카드가 올라옵니다. AI는 근거를 보여 주고 묻기만 합니다. 고르는 것은 진행자입니다." },
    { element: ".quotes", title: "근거",
      text: "지난 합의의 원문과 방금 나온 발언을 나란히 보여 줍니다. 유지, 변경, 이번만 예외, 보류 가운데 하나를 고르고 이유를 적으면 기록됩니다." },
    { element: ".live-bar .seg", title: "AI 목소리",
      text: "어긋나는 말이 나오면 AI가 목소리로 먼저 알립니다. 조용히 쓰고 싶으면 끕니다." },
    { element: ".live-top .tools", title: "회의 끝",
      text: "회의 끝을 누르면 결과 보고서로 넘어갑니다." },
    // 03 결과 보고서
    { element: ".report-agendas", title: "안건별 기록",
      text: "안건마다 무엇을 다뤘고 AI가 짚은 일을 어떻게 정했는지 남습니다." },
    { element: ".report-summary", title: "회의 요약",
      text: "회의 내용을 짧게 줄인 글과 숫자입니다. 결정은 진행자가 승인한 기록에서 그대로 가져옵니다." },
    { element: ".report-end", title: "마무리",
      text: "할 일을 Jira 에 올릴 파일로 내보내고 회의를 종료합니다." },
  ];

  const visible = (selector) => {
    const found = document.querySelector(selector);
    return Boolean(found && found.getClientRects().length);
  };

  const load = (tag, attributes) => new Promise((resolve, reject) => {
    const node = Object.assign(document.createElement(tag), attributes);
    node.onload = resolve;
    node.onerror = reject;
    document.head.append(node);
  });
  let ready; // 처음 누를 때 한 번만 받는다
  const library = () => ready ??= Promise.all([
    load("link", { rel: "stylesheet", href: here + "vendor/driver.css" }),
    load("script", { src: here + "vendor/driver.js.iife.js" }),
  ]);

  const button = Object.assign(document.createElement("button"), { type: "button", textContent: "사용법" });
  button.setAttribute("aria-label", "사용법 안내 시작");
  // 오른쪽 가장자리 가운데에 세로로 붙인다. 아래쪽은 회의 화면의 입력줄이, 위쪽은 스위치가 쓰고 있다.
  button.style.cssText = "position:fixed;right:0;top:50%;transform:translateY(-50%);z-index:900;padding:14px 6px;" +
    "border:0;border-radius:10px 0 0 10px;background:#3b3b46;color:#fff;font:inherit;font-size:13px;font-weight:600;" +
    "writing-mode:vertical-rl;letter-spacing:.08em;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.25)";
  button.addEventListener("click", async () => {
    try {
      await library();
    } catch {
      button.textContent = "사용법을 불러오지 못했습니다";
      return;
    }
    const steps = STEPS.filter((step) => visible(step.element)).map((step) => ({
      element: step.element, popover: { title: step.title, description: step.text },
    }));
    if (visible(".wrap .rows") && !visible(".sheet")) {
      steps.push({ popover: { title: "다음 안내",
        description: "회의를 시작한 뒤 “사용법”을 다시 누르면 회의 화면 안내가 이어집니다." } });
    }
    window.driver.js.driver({
      steps, showProgress: true, progressText: "{{current}} / {{total}}",
      nextBtnText: "다음", prevBtnText: "이전", doneBtnText: "끝",
    }).drive();
  });
  document.body.append(button);
})();
