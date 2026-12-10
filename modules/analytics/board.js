"use strict";
const $ = (s) => document.querySelector(s),
  D = JSON.parse($("#data").textContent);
const names = ["账号总览", "作品分析", "播放预测", "对标分析", "群聊总结"],
  colors = ["#ff914c", "#ff5399", "#ae80ff", "#559bff"];
const fmt = (n) =>
  n == null || !Number.isFinite(n)
    ? "—"
    : n.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
const pct = (n) => (n == null ? "—" : fmt(n) + "%"),
  short = (n) => (Math.abs(n) >= 10000 ? fmt(n / 10000) + "万" : fmt(n));
const day = (t) => t.slice(0, 10),
  time = (t) => t.slice(5, 16),
  last = (a) => a[a.length - 1],
  clip = (t) =>
    Array.from(t || "未命名")
      .slice(0, 11)
      .join("");
const group = (rows, key) => {
  const g = new Map();
  for (const r of rows) {
    const k = key(r);
    if (k != null) {
      if (!g.has(k)) g.set(k, []);
      g.get(k).push(r);
    }
  }
  return g;
};
const mean = (a) => {
  a = a.filter(Number.isFinite);
  return a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
};
const engagement = (w) =>
  w.plays > 0 && [w.likes, w.comments, w.shares].every(Number.isFinite)
    ? (100 * (w.likes + w.comments + w.shares)) / w.plays
    : null;
let tab = 0,
  charts = [],
  filter = "",
  metric = "plays";
const range = $("#range"),
  choice = $("#choice"),
  grid = $(".grid"),
  kpis = $(".kpis");
range.value = String(D.days);
if (D.demo) $("#mode").textContent = "合成数据演示";
function el(parent, tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function heading(box, tag, label, desc) {
  const head = el(box, "div", null, "tilehead");
  el(head, tag, label);
  const b = el(head, "button", "i", "tip"),
    note = el(box, "div", desc, "detail");
  note.hidden = true;
  b.title = desc;
  b.setAttribute("aria-label", label + "的说明");
  b.setAttribute("aria-expanded", "false");
  b.onclick = () => {
    note.hidden = !note.hidden;
    b.setAttribute("aria-expanded", String(!note.hidden));
  };
}
function spark(box, data) {
  const values = data.filter(Number.isFinite);
  if (values.length < 2 || box.querySelector("strong").textContent.length > 8)
    return;
  const small = Math.min(...values),
    large = Math.max(...values);
  const points = values
    .map((v, i) =>
      [
        (i * 100) / (values.length - 1),
        31 - (26 * (v - small)) / (large - small || 1),
      ].join(","),
    )
    .join(" ");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 104 36");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "polyline");
  path.setAttribute("points", points);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", 2.3);
  path.setAttribute("stroke-linejoin", "round");
  svg.append(path);
  box.append(svg);
}
function stats(items) {
  items.forEach(([name, val, note, series]) => {
    const box = el(kpis, "div");
    heading(box, "small", name, note);
    el(box, "strong", val);
    if (series) spark(box, series);
  });
}
function card(title, desc, cls) {
  const box = el(grid, "article", null, cls);
  heading(box, "h2", title, desc);
  return box;
}
function empty(box, reason = "暂无可用数据") {
  el(box, "div", reason, "empty");
}
function table(box, headers, rows) {
  if (!rows.length) return empty(box);
  const t = el(el(box, "div", null, "table"), "table"),
    head = el(el(t, "thead"), "tr");
  headers.forEach((k) => el(head, "th", k));
  const body = el(t, "tbody");
  for (const row of rows) {
    const tr = el(body, "tr");
    row.forEach((v) => el(tr, "td", v ?? "—"));
  }
}
function plot(box, options) {
  const node = el(box, "div", null, "plot"),
    chart = echarts.init(node, null, { renderer: "canvas" });
  charts.push(chart);
  chart.setOption({
    animation: false,
    backgroundColor: "transparent",
    color: colors,
    aria: { enabled: true },
    textStyle: { fontFamily: "sans-serif", color: "#babac8" },
    tooltip: { trigger: "axis", renderMode: "richText", confine: true },
    legend: {
      textStyle: { color: "#dddde5" },
      top: 0,
      left: 0,
      icon: "circle",
      itemWidth: 9,
      itemHeight: 9,
    },
    grid: { left: 10, right: 18, top: 48, bottom: 35, containLabel: true },
    ...options,
  });
}
const axis = {
  type: "value",
  splitLine: { lineStyle: { color: "#34343d" } },
  axisLabel: { formatter: short, color: "#b1b1be" },
};
function line(box, labels, sets, zoom = true) {
  if (!sets.some((s) => s[1].some(Number.isFinite))) return empty(box);
  plot(box, {
    xAxis: {
      type: "category",
      data: labels,
      boundaryGap: false,
      axisLabel: { hideOverlap: true, color: "#b1b1be" },
    },
    yAxis: axis,
    dataZoom: zoom
      ? [
          { type: "inside", filterMode: "none" },
          {
            height: 14,
            bottom: 4,
            showDetail: false,
            borderColor: "transparent",
            backgroundColor: "#25252f",
            fillerColor: "rgba(157,119,255,.19)",
            handleStyle: { color: "#b08aff", borderColor: "#b08aff" },
          },
        ]
      : [],
    series: sets.map(([name, data, dash], i) => ({
      name,
      data,
      type: "line",
      symbol: "circle",
      symbolSize: 6,
      showSymbol: data.length < 25,
      itemStyle: { color: colors[(i + (tab === 2 ? 3 : 0)) % 4] },
      lineStyle: {
        color:
          sets.length > 1
            ? colors[(i + (tab === 2 ? 3 : 0)) % 4]
            : new echarts.graphic.LinearGradient(
                0,
                0,
                1,
                0,
                colors.map((color, n) => ({ offset: n / 3, color })),
              ),
        width: 3,
        type: dash ? "dashed" : "solid",
      },
      areaStyle: !i
        ? {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(192,98,255,.28)" },
              { offset: 1, color: "rgba(120,92,235,.01)" },
            ]),
          }
        : undefined,
    })),
  });
}
function bars(box, rows, unit = "") {
  if (!rows.length) return empty(box);
  plot(box, {
    legend: { show: false },
    grid: { left: 6, right: 68, top: 12, bottom: 12, containLabel: true },
    xAxis: { ...axis, show: false },
    yAxis: {
      type: "category",
      inverse: true,
      data: rows.map((v) => v[0]),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: {
        width: Math.min(136, box.clientWidth * 0.32),
        overflow: "truncate",
        color: "#d6d6dd",
      },
    },
    series: [
      {
        type: "bar",
        barMaxWidth: 18,
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          color: (p) => colors[Math.floor((4 * p.dataIndex) / rows.length)],
        },
        data: rows.map((v) => v[1]),
        label: {
          show: true,
          position: "right",
          color: "#eeeef4",
          formatter: (p) => short(p.value) + unit,
        },
      },
    ],
  });
}
function options(items) {
  choice.replaceChildren();
  choice.hidden = !items.length;
  for (const [key, title] of items) choice.add(new Option(title, key));
  if (items.length) {
    choice.value = items.some((x) => x[0] === filter) ? filter : items[0][0];
    filter = choice.value;
  }
}
function within(t) {
  if (!+range.value) return true;
  const d = Date.parse(day(D.created)) - Date.parse(day(t));
  return d >= 0 && d < +range.value * 86400000;
}
function rank(rows, get) {
  return rows
    .map((w) => [w.title, get(w)])
    .filter((a) => Number.isFinite(a[1]))
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8);
}
function missing(msg) {
  $("#note").textContent = "";
  kpis.hidden = true;
  const panel = el(grid, "article", null, "wide");
  empty(panel, msg);
}
function overview() {
  const series = D.series.filter((s) => within(s.time)),
    latest = last(series) || {},
    works = series.length ? D.works : [];
  const fans = [
    ...group(
      D.fans.filter((f) => within(f.time)),
      (f) => day(f.time),
    ).values(),
  ].map(last);
  if (!series.length && !fans.length)
    return missing("暂无快照，请先导出作品或切换时间范围。");
  $("#note").textContent = latest.time
    ? "快照 " + latest.time.slice(0, 16) + " · " + fmt(latest.works) + " 条作品"
    : "先导出作品，再生成报告";
  stats([
    [
      "作品总播放",
      fmt(latest.plays),
      "最新快照 · " + fmt(latest.works) + " 条作品",
      series.map((v) => v.plays),
    ],
    [
      "点赞",
      fmt(latest.likes),
      "评论 " + fmt(latest.comments),
      series.map((v) => v.likes),
    ],
    [
      "总粉丝",
      fmt(last(fans)?.total_fans),
      last(fans)?.time.slice(0, 16) || "等待核实粉丝数",
      fans.map((v) => v.total_fans),
    ],
    [
      "当日粉丝变化",
      fmt(last(fans)?.today_new_fans),
      "相对前日末次或当日首次记录",
      fans.map((v) => v.today_new_fans),
    ],
  ]);
  line(
    card("播放量趋势", "每个点代表一次作品导出 · 拖动下方滑块缩放", "big"),
    series.map((s) => time(s.time)),
    [["播放量", series.map((s) => s.plays)]],
  );
  bars(
    card("作品涨粉排行", "按最新快照中的作品粉丝增量排序", "side"),
    rank(works, (w) => w.follower_gain),
  );
  line(
    card("互动趋势", "点击图例可筛选"),
    series.map((s) => time(s.time)),
    [
      ["点赞", "likes"],
      ["评论", "comments"],
      ["收藏", "favorites"],
      ["分享", "shares"],
    ].map(([n, k]) => [n, series.map((s) => s[k])]),
  );
  bars(
    card("互动率排行", "（点赞 + 评论 + 分享）÷ 播放量"),
    rank(works, engagement),
    "%",
  );
  line(
    card("粉丝总量", "每天最后一次核实的粉丝数"),
    fans.map((r) => day(r.time)),
    [["总粉丝", fans.map((r) => r.total_fans)]],
  );
  line(
    card("每日粉丝变化", "跨日缺失时只展示当日可测差值"),
    fans.map((r) => day(r.time)),
    [["粉丝变化", fans.map((r) => r.today_new_fans)]],
  );
}
function scatter(title, desc, rows, x, y) {
  const box = card(title, desc),
    points = rows
      .map((w) => [x(w), y(w), w.title])
      .filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b));
  if (!points.length) return empty(box);
  plot(box, {
    legend: { show: false },
    grid: { left: 12, top: 16, bottom: 24, right: 24, containLabel: true },
    xAxis: axis,
    yAxis: axis,
    tooltip: {
      trigger: "item",
      renderMode: "richText",
      confine: true,
      formatter: (p) =>
        clip(p.data[2]) + "\n" + fmt(p.data[0]) + "  /  " + fmt(p.data[1]),
    },
    series: [
      {
        type: "scatter",
        symbolSize: 11,
        itemStyle: { color: colors[box.parentNode.childElementCount % 4] },
        data: points,
      },
    ],
  });
}
function content() {
  const list = D.series.length && within(last(D.series).time) ? D.works : [],
    genres = group(list, (w) => w.genre || "未标明");
  if (!list.length) return missing("暂无作品，请先导出作品或切换时间范围。");
  options([["", "全部体裁"], ...[...genres.keys()].map((g) => [g, g])]);
  const rows = filter ? genres.get(filter) : list;
  $("#note").textContent = "最新快照 · 按体裁筛选";
  stats([
    ["作品数", fmt(rows.length), "当前筛选"],
    ["平均完播率", pct(mean(rows.map((r) => r.finish_rate))), "各作品等权"],
    ["平均封面点击率", pct(mean(rows.map((r) => r.cover_ctr))), "仅含非空值"],
    [
      "平均 2 秒跳出率",
      pct(mean(rows.map((r) => r.bounce_2s_rate))),
      "仅含非空值",
    ],
  ]);
  const top = card(
    "作品表现排行",
    "按播放量从高到低排列 · 缺失值显示为 —",
    "wide",
  );
  table(
    top,
    [
      "作品",
      "发布",
      "播放",
      "互动率",
      "完播率",
      "5 秒完播",
      "封面点击",
      "涨粉",
    ],
    rows.map((w) => [
      w.title,
      w.publish_date,
      fmt(w.plays),
      pct(engagement(w)),
      pct(w.finish_rate),
      pct(w.five),
      pct(w.cover_ctr),
      fmt(w.follower_gain),
    ]),
  );
  const box = card(
    "单条作品增长",
    "仅连接同一作品的快照 · 临时匹配依据为标题和精确发布时间",
    "wide",
  );
  const byId = group(
      D.history.filter((r) => within(r.time)),
      (r) => r.work_key,
    ),
    sel = el(box, "select");
  for (const w of rows)
    if (byId.has(w.work_key))
      sel.add(
        new Option(
          w.title +
            " · " +
            w.publish_date +
            (w.identity_source === "platform"
              ? " · " + w.work_key.slice(-6)
              : " · 临时匹配"),
          w.work_key,
        ),
      );
  const pane = el(box, "div");
  function draw() {
    if (pane.firstChild) {
      const old = echarts.getInstanceByDom(pane.firstChild);
      if (old) {
        charts = charts.filter((c) => c !== old);
        old.dispose();
      }
      pane.replaceChildren();
    }
    const s = byId.get(sel.value) || [];
    line(
      pane,
      s.map((r) => time(r.time)),
      [["播放", s.map((r) => r.plays)]],
    );
  }
  sel.hidden = !sel.length;
  sel.onchange = draw;
  draw();
  scatter(
    "完播率与播放量",
    "横轴为完播率（%），纵轴为播放量",
    rows,
    (w) => w.finish_rate,
    (w) => w.plays,
  );
  scatter(
    "开头流失与播放量",
    "横轴为 2 秒跳出率（%），纵轴为播放量",
    rows,
    (w) => w.bounce_2s_rate,
    (w) => w.plays,
  );
  scatter(
    "封面点击与播放量",
    "横轴为封面点击率（%），纵轴为播放量",
    rows,
    (w) => w.cover_ctr,
    (w) => w.plays,
  );
  scatter(
    "收藏分享与涨粉",
    "横轴为收藏与分享之和，纵轴为粉丝增量",
    rows,
    (w) =>
      w.favorites != null && w.shares != null ? w.favorites + w.shares : null,
    (w) => w.follower_gain,
  );
  const heat = card("发布时间分布", "北京时间 · 颜色越深，该小时发布作品越多"),
    points = [
      ...group(
        rows.filter((w) => w.hour != null),
        (w) => w.hour + "-" + w.weekday,
      ).values(),
    ].map((a) => [a[0].hour, a[0].weekday, a.length]);
  if (points.length)
    plot(heat, {
      legend: { show: false },
      tooltip: {
        trigger: "item",
        renderMode: "richText",
        formatter: (p) =>
          "周" +
          "一二三四五六日"[p.data[1]] +
          " " +
          p.data[0] +
          " 时 · " +
          p.data[2] +
          " 条",
      },
      xAxis: {
        type: "category",
        data: Array.from({ length: 24 }, (_, i) => i),
      },
      yAxis: {
        type: "category",
        inverse: true,
        data: [..."一二三四五六日"].map((c) => "周" + c),
      },
      visualMap: {
        show: false,
        min: 0,
        max: Math.max(...points.map((p) => p[2])),
        inRange: {
          color: ["#262634", "#549cff", "#ac83ff", "#ff5399", "#ff924c"],
        },
      },
      series: [{ type: "heatmap", data: points }],
    });
  else empty(heat, "缺少准确发布时间");
  bars(
    card("体裁与平均播放", "每种体裁下单条作品的平均播放"),
    [...group(rows, (w) => w.genre || "未标明").entries()]
      .map(([k, a]) => [k, mean(a.map((w) => w.plays))])
      .filter((a) => a[1] != null),
  );
}
function prediction() {
  const records = D.tracking.filter((t) => within(t.checkpoint_time)),
    groups = group(records, (t) => t.work_key);
  if (!records.length)
    return missing(
      "暂无首日检查点。请切换时间范围，或在作品发布后 24 小时内采集。",
    );
  options(
    [...groups]
      .reverse()
      .map(([k, r]) => [
        k,
        last(r).title +
          " · " +
          last(r).publish_date.slice(5, 16) +
          " · " +
          (last(r).video_id?.slice(-6) || "临时匹配"),
      ]),
  );
  const rows = groups.get(filter) || [],
    l = last(rows) || {},
    errors = D.tracking
      .filter((r) => r.actual_time && within(r.actual_time))
      .map((r) => r.absolute_pct_error)
      .filter(Number.isFinite);
  $("#note").textContent = "首日追踪 · 7 天目标 · 评分非命中概率";
  stats([
    [
      "检查点播放量",
      fmt(l.plays),
      l.checkpoint_time?.slice(0, 16) || "尚未追踪",
    ],
    [
      "7 天播放预测",
      fmt(l.predicted_final_plays),
      l.predicted_tier || "需至少 3 个同期样本及正播放量",
    ],
    [
      "置信评分",
      pct(l.confidence == null ? null : l.confidence * 100),
      "同期作品 " + fmt(l.peer_count) + " 条",
    ],
    [
      "7 天实测",
      fmt(l.actual_7d),
      l.actual_time?.slice(0, 16) || "需在第 168–192 小时采集",
    ],
  ]);
  if (!l.predicted_final_plays)
    el(
      grid,
      "p",
      rows.length
        ? "同期样本少于 3 条或播放量为零，暂不预测。"
        : "暂无首日检查点，请在发布后 24 小时内采集。",
      "reason",
    );
  const graph = card(
    "播放与预测",
    "实线为当时累计播放，虚线为各检查点对同一 7 天目标的估计",
    "big",
  );
  line(
    graph,
    rows.map((r) => fmt(r.hours_since_publish) + "h"),
    [
      ["实际播放", rows.map((r) => r.plays)],
      ["7 天预测", rows.map((r) => r.predicted_final_plays), true],
    ],
  );
  table(
    card(
      "回测与校准",
      "本作品按选中检查点计算，全局按期内结算的检查点等权计算平均绝对百分比误差",
      "side",
    ),
    ["指标", "数值"],
    [
      ["本作品误差", pct(mean(rows.map((r) => r.absolute_pct_error)))],
      ["期内结算误差", pct(mean(errors))],
      ["已结算检查点", fmt(errors.length)],
      ["同期倍率中位数", fmt(l.cohort_ratio)],
      ["历史校准系数", fmt(l.calibration)],
      [
        "当前追踪",
        rows.length ? (l.tracking_active ? "首日内" : "首日结束") : "—",
      ],
    ],
  );
  const peers = [],
    seen = new Set();
  if (rows.length)
    for (const p of D.tracking
      .filter(
        (p) =>
          p.work_key !== filter &&
          p.actual_time &&
          p.actual_time < l.checkpoint_time &&
          p.plays > 0 &&
          p.actual_7d >= p.plays,
      )
      .sort(
        (a, b) =>
          Math.abs(a.hours_since_publish - l.hours_since_publish) -
          Math.abs(b.hours_since_publish - l.hours_since_publish),
      )) {
      if (
        Math.abs(p.hours_since_publish - l.hours_since_publish) >
          Math.min(1, Math.max(0.25, l.hours_since_publish * 0.15)) ||
        seen.has(p.work_key)
      )
        continue;
      seen.add(p.work_key);
      peers.push([
        p.title,
        fmt(p.hours_since_publish),
        fmt(p.plays),
        fmt(p.actual_7d),
        fmt(p.actual_7d / p.plays),
      ]);
    }
  table(
    card(
      "同期参照作品",
      "以选中作品最后一个检查点为准，仅选当时已结算的历史作品",
      "wide",
    ),
    ["作品", "发布后小时", "同期播放", "7 天实测", "增长倍率"],
    peers,
  );
  table(
    card(
      "首日追踪记录",
      "按采集时间倒序 · 增速使用两次实际采集的时间差",
      "wide",
    ),
    [
      "采集时间",
      "小时",
      "播放",
      "每小时增速",
      "累计增长",
      "互动率",
      "预测",
      "误差",
    ],
    rows
      .slice()
      .reverse()
      .map((r) => [
        r.checkpoint_time.slice(0, 16),
        fmt(r.hours_since_publish),
        fmt(r.plays),
        fmt(r.plays_per_hour),
        fmt(r.cumulative_growth),
        pct(r.engagement_rate),
        fmt(r.predicted_final_plays),
        pct(r.absolute_pct_error),
      ]),
  );
}
function number(v) {
  const m = String(v ?? "")
    .replaceAll(",", "")
    .match(/^(\d+(?:\.\d+)?)([万亿]?)$/);
  return m ? Number(m[1]) * { "": 1, 万: 10000, 亿: 100000000 }[m[2]] : null;
}
function benchmark() {
  const samples = [
    ...group(
      D.benchmarks.filter((b) => within(b.time)),
      (r) => r.key,
    ).values(),
  ].map((a) => a[0]);
  if (!samples.length)
    return missing("暂无对标样本，请先采集公开主页或切换时间范围。");
  options([["", "全部对标账号"], ...samples.map((b) => [b.key, b.name])]);
  const runs = filter ? samples.filter((b) => b.key === filter) : samples,
    rows = runs.flatMap((b) => b.cards.map((w) => ({ ...w, author: b.name })));
  $("#note").textContent = "每个账号展示最新有效批次";
  const topics = rows.filter((r) => r.topic),
    dates = rows.filter((r) => r.date);
  stats([
    ["对标账号", fmt(runs.length), "按公开主页去重"],
    ["样本作品", fmt(rows.length), "仅可见卡片"],
    ["分析选题", fmt(topics.length), "来自单条拆解"],
    ["有发布时间", fmt(dates.length), "缺失时不估算发布频率"],
  ]);
  table(
    card(
      "账号横向对比",
      "每个账号样本量可能不同，均值仅统计有明确标签的作品",
      "wide",
    ),
    ["账号", "采集时间", "作品数", "平均播放", "平均点赞", "覆盖状态"],
    runs.map((b) => [
      b.name,
      b.time.slice(0, 16),
      b.cards.length,
      fmt(mean(b.cards.map((c) => number(c.plays)))),
      fmt(mean(b.cards.map((c) => number(c.likes)))),
      { end: "已到底", limit: "达到上限" }[b.reason] || "部分覆盖",
    ]),
  );
  const high = card(
    "高表现作品",
    "按选中的单一指标排名，万或亿为近似值",
    "wide",
  );
  const s = el(high, "select");
  s.setAttribute("aria-label", "排名指标");
  for (const [k, n] of [
    ["plays", "播放"],
    ["likes", "点赞"],
    ["comments", "评论"],
  ])
    s.add(new Option(n, k));
  s.value = metric;
  s.onchange = () => {
    metric = s.value;
    render();
  };
  const ranked = rows
    .filter((w) => number(w[metric]) != null)
    .sort((a, b) => number(b[metric]) - number(a[metric]))
    .slice(0, 10);
  table(
    high,
    ["作品", "账号", "播放", "点赞", "评论", "同类选题"],
    ranked.map((w) => [
      w.title,
      w.author,
      w.plays,
      w.likes,
      w.comments,
      w.topic,
    ]),
  );
  const freq = group(dates, (w) => day(w.date));
  bars(
    card("样本发布频率", "仅统计卡片含日期的样本，展示最近十个发布日"),
    [...freq.keys()]
      .sort()
      .reverse()
      .slice(0, 10)
      .map((d) => [d, freq.get(d).length]),
  );
  const structures = group(
    rows.flatMap((w) => (Array.isArray(w.structure) ? w.structure : [])),
    (s) => String(s),
  );
  bars(
    card("内容结构分布", "来自已归档的叙事结构标签"),
    [...structures]
      .map(([s, a]) => [s, a.length])
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8),
  );
  const themes = group(ranked, (w) => w.topic);
  bars(
    card("高表现作品的选题", "统计当前排名前十且已有拆解的作品", "wide"),
    [...themes].map(([s, a]) => [String(s), a.length]),
  );
  for (const [k, title] of [
    ["topics", "选题库"],
    ["plan", "内容排期"],
  ])
    table(
      card(title, "来自该批次归档的分析结果"),
      ["内容", "来源"],
      runs.flatMap((b) => b[k].map((v) => [v, b.name])),
    );
}
function groupSummaries() {
  const all = (D.group_summaries || []).filter((row) => within(row["日期"]));
  if (!all.length) return missing("所选日期内暂无已归档的群聊总结，可切换到全部时间查看。");
  const groups = [...new Set(all.map((row) => row["群"]))];
  options([["", "全部群聊"], ...groups.map((name) => [name, name])]);
  const rows = filter ? all.filter((row) => row["群"] === filter) : all;
  $("#note").textContent = "按日报日期排列 · " + rows.length + " 条话题摘要";
  kpis.hidden = true;
  const box = card("讨论重点", "按话题整理已归档的核心要点。", "wide");
  for (const row of rows) {
    const item = el(box, "div", null, "digest");
    el(item, "small", row["日期"] + "　·　" + row["群"]);
    el(item, "h3", row["话题"]);
    const list = el(item, "ul");
    for (const point of row["要点"]) el(list, "li", point);
  }
}
function render() {
  charts.forEach((c) => c.dispose());
  charts = [];
  grid.replaceChildren();
  kpis.replaceChildren();
  kpis.hidden = false;
  choice.hidden = true;
  document
    .querySelectorAll("nav button")
    .forEach((b, i) => b.setAttribute("aria-current", String(tab === i)));
  $("h1").textContent = names[tab];
  [overview, content, prediction, benchmark, groupSummaries][tab]();
  $("footer").textContent =
    "生成于 " + D.created + " · 北京时间 · 仅供本地查看";
}
names.forEach(
  (n, i) =>
    (el($("nav"), "button", n).onclick = () => {
      tab = i;
      filter = "";
      render();
    }),
);
range.onchange = () => {
  filter = "";
  render();
};
choice.onchange = () => {
  filter = choice.value;
  render();
};
window.addEventListener("resize", () => charts.forEach((c) => c.resize()));
render();
