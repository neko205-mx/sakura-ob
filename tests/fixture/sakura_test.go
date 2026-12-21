package web

// Integration fixture for the sakura-ob external theme. It is compiled into
// the obblog test binary with `go test -overlay` by tests/fixture/run.sh so the
// framework repository is never modified.

import (
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"
)

const sakuraStory = `从藤泽出发时，薄雾还没散。绿皮电车开进两排矮房之间，晾衣杆上的白衬衫几乎要擦过窗玻璃。再过两个弯，右手边忽然亮了起来。

## 从车窗望出去

在七里滨下车，口袋里还装着一张没用完的车票。我把相机收了起来，先沿着海边走一段。路旁的小店刚把面包摆上木架。

> 第一眼的海不是蓝色的。那一刻，它只是一大片碎银。

### 站台的另一端

等下一班车时，听到平交道的铃声从很远的地方传过来。那天留下的照片里，我最喜欢这张。

![[hero-sea.webp]]

## 把时间留给散步

| 站名 | 停留 | 记忆 |
| --- | ---: | --- |
| 江之岛 | 45 分钟 | 小巷里的面包店 |
| 七里滨 | 60 分钟 | 浪花和冲浪板 |
| 长谷 | 30 分钟 | 柔和的夕阳 |

从七里滨到长谷只有几站。出发前我还在本子上认真算过步行时间：如果走三公里，按每小时四公里的速度，$t = \frac{3}{4}$ 小时就能到。实际却走了快两个钟头，因为每一条通向海边的岔路，都值得拐进去看一眼。

### 一份简单的路线

晚上回家整理照片，顺手写了几行代码，按当天的顺序给相册列出地点。

` + "```go\nfor _, stop := range []string{\"江之岛\", \"七里滨\", \"长谷\"} {\n    fmt.Println(stop)\n}\n```\n" + `
## 从车窗望出去

返程时，我换到了另一侧的座位。玻璃上映着橙色的灯和远处渐渐暗下来的海。那本在车上读完的书，后来也写进了 [[story-02|夜色里的笔记]]。

![[hero-night.webp]]

%% COMMENT_NOT_PUBLIC %%
`

func TestSakuraOB(t *testing.T) {
	const theme = "sakura-ob"
	src := os.Getenv("SAKURA_THEME_DIR")
	if src == "" {
		t.Fatal("use tests/fixture/run.sh")
	}
	a, vault, data := publishFixture(t)
	h := testHandler(t, a)
	root := filepath.Join(data, "themes", theme)
	initial := os.Getenv("SAKURA_UPGRADE_FROM")
	if initial == "" {
		initial = src
	}
	if err := os.CopyFS(root, os.DirFS(initial)); err != nil {
		t.Fatal(err)
	}
	meta := a.publications.Metadata()
	meta.Title = "Neko Notes"
	meta.Author = "Neko"
	meta.Description = "在海风与电车声里，收集日常的微小光亮。"
	meta.Footer = "© 2026 Neko Notes"
	if _, err := a.publications.SetBlog(meta); err != nil {
		t.Fatal(err)
	}
	write := func(name string, b []byte) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(vault, name), b, 0600); err != nil {
			t.Fatal(err)
		}
	}
	covers := []string{"hero-sea.webp", "hero-night.webp", "hero-spring.webp"}
	for i, name := range covers {
		b, err := os.ReadFile(filepath.Join(root, "assets/images", name))
		if os.IsNotExist(err) {
			covers[i] = ""
			continue
		}
		if err != nil {
			t.Fatal(err)
		}
		write(name, b)
	}
	entries := []struct{ title, category, summary string }{
		{"乘着江之电，去看春天的海", "旅行", "坐上开往镰仓的绿色电车，看海面闪着细碎的光。没有赶路的日子，连站台上的风都格外温柔。"},
		{"月光落在城市的屋顶上", "摄影", "夜幕降临之前，爬上熟悉的天台。远处是渐次亮起的窗，头顶是星星与晚归的云。"},
		{"樱花开过的那条小路", "生活", "沿着河岸走到车站，积攒了一整个冬天的花苞，都在这个晴朗的清晨打开了。"},
		{"写给夏天的一封信", "生活", "翻出去年夹在旧书里的车票，我想起码头那家卖柠檬汽水的小店。下次去吹海风时，记得带两瓶回来。"},
		{"把旧唱片装进口袋", "音乐", "把屋子里那一排唱片重新听过，给每个上班的清晨挑一首。第一首是雨声里慢慢响起来的钢琴。"},
		{"雨天的书店", "阅读", "街角的书店给湿漉漉的客人准备了一块干毛巾。我原想在这里避雨，最后却读完了一整本诗集。"},
		{"风吹过镰仓的街角", "旅行", "巷子尽头是一家做铜锣烧的小铺，门帘下面探出一只花猫。等红豆馅出锅的时候，我跟它做了朋友。"},
		{"关于一杯手冲咖啡", "生活", "最近给磨豆机换了一副新刀盘。用同一包豆子试了三个刻度，原来喝起来像青苹果的酸味也能这样温和。"},
		{"周末，在河边骑行", "旅行", "单车沿着堤坝走了十公里，遇见一群正在练习划艇的学生。返程时风向变了，正好推着我回家。"},
		{"从零开始整理我的笔记：标签、双链与每周回顾的实践", "技术", "我不再急着给新笔记找文件夹。先记下事件和相关的人，周日晚上再沿着双链回顾，这样更容易找到值得接着写的主题。"},
		{"一只猫的午后", "生活", "太阳从窗台的一头挪到另一头，猫也跟着挪了三次。挪到第四次的时候，我的键盘就被它征用了。"},
		{"晚霞和一扇向西的窗", "摄影", "厨房的瓷砖忽然染上淡淡的橙色，我关掉灯，把镜头对准那扇映着云的窗。"},
		{"在山脚下等一场雪", "旅行", "民宿老板说雪一般会在半夜落下来。我在炉边守到十点就睡着了，醒来时窗外已经没有了小路。"},
		{"慢慢走过京都", "旅行", "清晨顺着鸭川走，路过一家还在开门的早餐铺。那碗热汤和刚烤好的饭团，是这次旅行最好的开始。"},
		{"三本陪我过冬的书", "阅读", "一部航海日记、一本写庭院的随笔，还有小时候最喜欢的童话。三本书把短短的冬日拉得很长。"},
		{"在灯塔下寄出明信片", "旅行", "海风吹乱了手里的纸，我借了邮局门前的一张长椅，写下今天看到的三种蓝色。"},
		{"入秋后第一碗栗子饭", "生活", "剥栗子比想象中费时间。好在揭开锅盖的时候，软糯的栗子和米饭都带着恰到好处的甜味。"},
		{"旅行相机里的颜色", "摄影", "整理同一条街道在不同季节的照片，才发现秋天的树叶和冬日傍晚的路灯其实很接近。"},
		{"写一段小小的旋律", "音乐", "先在琴键上敲出雨滴落在窗台的节拍，再添上简单的和弦。今晚的练习就留在这八个小节里。"},
		{"有风的站台", "旅行", "站台旁边开满了小黄花。等车的十分钟里，列车没来，倒是先等到了一群慢悠悠的蝴蝶。"},
		{"把日子写成诗", "阅读", "试着每天写三行字：第一行记下天气，第二行写一个声音，第三行留给一件想起就会笑的事。"},
		{"一间开到深夜的花店", "生活", "加班回来，车站旁的花店还亮着灯。我买了一小束雏菊，插在洗干净的玻璃汽水瓶里。"},
		{"你好，这是第一篇日记", "生活", "给小站起名的时候，猫正躺在手边打呼噜。今后这里会有照片、旅行笔记，还有偶尔冒出来的技术随笔。"},
		{"没有封面的长标题文章：关于在冬天整理书架、给旧书换一张书皮，以及重新读一遍序言的闲话", "阅读", "有些书买回来很久都没翻开。趁着周末把它们搬到窗边，一本本擦掉书脊上的灰。"},
	}
	posts := make([]publicationInfo, len(entries))
	for i, entry := range entries {
		tags := entry.category
		extra := ""
		if i < len(covers) {
			tags += ", 精选"
			extra = fmt.Sprintf("  summary: %s\n", entry.summary)
			if covers[i] != "" {
				extra += fmt.Sprintf("  cover:\n    publishAttachment: %s\n", covers[i])
			}
		}
		body := entry.summary
		if i == 0 {
			body = sakuraStory
		}
		note := fmt.Sprintf("---\ntitle: %s\ntags: [%s]\ncategories: [%s]\nsecret: YAML_NOT_PUBLIC\npublicFields:\n  sticky: %t\n%s---\n\n%s\n", entry.title, tags, entry.category, i == 0, extra, body)
		name := fmt.Sprintf("story-%02d.md", i+1)
		write(name, []byte(note))
		date := time.Date(2026, 4, 12, 5, 0, 0, 0, time.UTC).AddDate(0, 0, -12*i)
		posts[i] = publishForTest(t, a, name, &date)
	}
	const notice = "春天的列车已经到站。欢迎来这里读一封慢慢写的信。"
	settings := readThemeSettings(t, h, theme)
	draft := map[string]any{"revision": settings.Revision, "values": map[string]any{
		"notice":     notice,
		"bio":        "住在海边的人，喜欢电车、胶片和慢慢写的字。",
		"scrollHint": "往下看看",
		"social": []map[string]string{
			{"label": "GitHub", "link": "https://github.com/", "icon": "github"},
			{"label": "相册", "link": "/archives?tag=精选", "icon": "camera"},
			{"label": "关于我", "link": "/pages/about", "icon": "user"},
		},
	}}
	admin := func(method, path string, input any, status int) string {
		t.Helper()
		w := editRequest(h, method, path, input)
		if w.Code != status {
			t.Fatalf("%s %s: %d %s", method, path, w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	preview := admin("POST", "/admin/theme-preview/"+theme+"?path=/", draft, 200)
	if !strings.Contains(preview, notice) || !strings.Contains(preview, "/theme-assets/"+theme+"/base.css") || strings.Contains(publicGet(a, "/").Body.String(), notice) {
		t.Fatal("draft preview leaked or did not render notice")
	}
	admin("PUT", "/admin/api/themes/"+theme+"/settings", draft, 200)
	activate := func(id string) { t.Helper(); admin("POST", "/admin/api/themes", map[string]string{"id": id}, 200) }
	activate(theme)
	// Optional real upgrade: save with the old schema first, then replace only
	// theme files inside the disposable test site. Never rewrite the site settings.
	if initial != src {
		prior := publicGet(a, "/").Body.String()
		if !strings.Contains(prior, notice) || strings.Contains(prior, "appearance.mjs") {
			t.Fatal("expected a configured, pre-1.2 site")
		}
		err := filepath.WalkDir(src, func(path string, d os.DirEntry, err error) error {
			if err != nil {
				return err
			}
			rel, err := filepath.Rel(src, path)
			if err != nil {
				return err
			}
			target := filepath.Join(root, rel)
			if d.IsDir() {
				return os.MkdirAll(target, 0755)
			}
			content, err := os.ReadFile(path)
			if err != nil {
				return err
			}
			return os.WriteFile(target, content, 0644)
		})
		if err != nil {
			t.Fatal(err)
		}
		upgraded := publicGet(a, "/").Body.String()
		if !strings.Contains(upgraded, notice) || !strings.Contains(upgraded, "appearance.mjs") || !strings.Contains(upgraded, "往下看看") {
			t.Fatal("upgraded theme lost prior settings or failed to reload")
		}
	}
	for _, p := range []struct {
		slug, title, template, source, subtitle string
	}{
		{"timeline", "时光轴", theme + "/timeline", "在这里，把走过的日子一篇篇收好。", "按月份回看"},
		{"friends", "友链", theme + "/friends", "## 邻居们\n\n- [海风邮局](https://example.org/ \"从海边寄来的明信片\")\n- [山间小屋](https://example.com/ \"一个关于阅读的角落\")", ""},
		{"about", "关于", "", "你好，我是 Neko。喜欢电车、海岸和偶尔跑进镜头的猫。\n\n## 关于小站\n\n这里是我散步、读书和拍照时攒下的日常片段。", "一个慢慢更新的小站"},
	} {
		fields := map[string]any{}
		if p.subtitle != "" {
			fields["subtitle"] = p.subtitle
		}
		payload := map[string]any{"slug": p.slug, "title": p.title, "template": p.template, "source": p.source}
		if len(fields) > 0 {
			payload["fieldTheme"] = theme
			payload["fields"] = fields
		}
		admin("POST", pagesAPI, payload, 201)
	}
	check := func(path string, code int, tokens ...string) string {
		t.Helper()
		w := publicGet(a, path)
		body := w.Body.String()
		if w.Code != code {
			t.Fatalf("%s: %d %.300s", path, w.Code, body)
		}
		for _, s := range tokens {
			if !strings.Contains(body, s) {
				t.Fatalf("%s missing %q", path, s)
			}
		}
		for _, s := range []string{"YAML_NOT_PUBLIC", "COMMENT_NOT_PUBLIC", "ZgotmplZ", "PRIVATE_TITLE", "PRIVATE_BODY"} {
			if strings.Contains(body, s) {
				t.Fatalf("%s includes %q", path, s)
			}
		}
		return body
	}
	page := func(path string, tokens ...string) string {
		t.Helper()
		return check(path, 200, append(tokens, "data-ob-page", "/theme-client.mjs", "/theme-assets/"+theme+"/")...)
	}

	home := page("/", notice, `data-layout="800"`, `data-height="standard"`, `data-mode-hero="fixed"`, "id=\"hero\"", "sk-hero", "sk-feature-grid", "data-post-card", "sk-card", "https://github.com/", "春天的海", "sk-card-excerpt")
	if !strings.Contains(home, `href="`+posts[0].URL+`"`) || !strings.Contains(home, `rel="next"`) || strings.Contains(home, "sk-reading-grid") || !strings.Contains(home, "home.css") || !strings.Contains(home, "home.mjs") {
		t.Fatalf("home page structure unexpected")
	}
	if strings.Contains(home, "reading.css") || strings.Contains(home, "reader.mjs") {
		t.Fatal("reading resources leaked into index")
	}
	second := page("/?page=2", entries[22].title, "sk-card")
	if strings.Contains(second, `id="hero"`) || strings.Contains(second, notice) || strings.Contains(second, `sk-hero`) {
		t.Fatal("first-page hero/notice repeated on page 2")
	}
	postBody := page(posts[0].URL, "站台的另一端", "<table", "<pre", "<math", "sk-outline", "sk-tags", "sk-adjacent", "sk-related", "sk-author", "sk-license", posts[1].URL)
	if strings.Contains(postBody, `class="sk-reward"`) {
		t.Fatal("reward must be opt-in")
	}
	if !strings.Contains(postBody, "reading.css") || !strings.Contains(postBody, "reader.mjs") || strings.Contains(postBody, "home.css") {
		t.Fatal("post view resources unexpected")
	}
	// A post without a cover is assigned to one of four stable gallery slots.
	noCover := page(posts[23].URL, "没有封面的长标题文章", `class="sk-banner-img" src="/theme-assets/sakura-ob/images/`, "sk-post-banner", "sk-license")
	if !strings.Contains(noCover, "sk-adjacent") {
		t.Fatal("no-cover post missing adjacent navigation")
	}
	archive := page("/archives", "sk-year", "sk-chips", "分类", "标签", entries[0].title)
	if !strings.Contains(archive, "archive.css") || strings.Contains(archive, "home.css") {
		t.Fatal("archive resources unexpected")
	}
	filtered := page("/archives?tag="+url.QueryEscape("精选"), `aria-current="true"`, "匹配")
	if !strings.Contains(filtered, "sk-chip") {
		t.Fatal("tag filter missing chips")
	}
	page("/archives?category="+url.QueryEscape("旅行"), entries[0].title)
	searchPage := page("/archives?q="+url.QueryEscape("江之电"), "sk-result-list", "搜索：")
	if !strings.Contains(searchPage, entries[0].title) {
		t.Fatal("search page missing match")
	}
	authorPage := page("/author", "Neko", entries[0].title)
	if !strings.Contains(authorPage, "sk-archive") {
		t.Fatal("author page did not use archive layout")
	}
	timeline := page("/pages/timeline", "sk-timeline", "2026-04", "按月份回看")
	if !strings.Contains(timeline, "timeline.css") || !strings.Contains(timeline, "sk-timeline-item") {
		t.Fatal("timeline page missing styles or items")
	}
	timeline2 := page("/pages/timeline?page=2", entries[22].title)
	if strings.Contains(timeline2, entries[0].title) || strings.Contains(timeline2, "story-01") {
		t.Fatal("timeline page 2 repeated first page")
	}
	friends := page("/pages/friends", "海风邮局", "friend-link-card", "从海边寄来的明信片")
	if !strings.Contains(friends, "friends.css") || !strings.Contains(friends, "/page-templates.css") {
		t.Fatal("friends page missing styles")
	}
	page("/pages/about", "喜欢电车", "一个慢慢更新的小站", "sk-page-banner")
	notFound := check("/404", 404, "data-ob-page", "这页走丢了", "最近文章")
	if !strings.Contains(notFound, entries[0].title) {
		t.Fatal("404 page missing recent posts")
	}
	check("/api/search?q="+url.QueryEscape("平交道的铃声"), 200, posts[0].URL)
	var feed struct {
		Total int
		Posts []struct{ CoverURL string }
	}
	if err := json.Unmarshal([]byte(check("/api/posts", 200)), &feed); err != nil || feed.Total != len(entries) || len(feed.Posts) != 20 {
		t.Fatal("unexpected article list", err)
	}
	for i, post := range feed.Posts[:3] {
		if covers[i] == "" {
			continue
		}
		if !strings.HasPrefix(post.CoverURL, "/media/") || publicGet(a, post.CoverURL).Code != 200 {
			t.Fatal("published cover unavailable", post.CoverURL)
		}
	}
	// Draft preview of a full-layout page template.
	previewPage := editRequest(h, "GET", "/admin/theme-preview/"+theme+"?path="+url.QueryEscape("/pages/timeline"), nil)
	if previewPage.Code != 200 || !strings.Contains(previewPage.Body.String(), "sk-timeline") || !strings.Contains(previewPage.Body.String(), "timeline.css") {
		t.Fatalf("timeline preview failed: %d %.300s", previewPage.Code, previewPage.Body.String())
	}

	// Manual feature cards use the repeater and do not require a tag query.
	state := readThemeSettings(t, h, theme)
	compact := admin("POST", "/admin/theme-preview/"+theme+"?path=/", map[string]any{
		"revision": state.Revision,
		"values": map[string]any{"homeWidth": "1060", "cardSide": "left", "cardMotion": false,
			"heroMode": "random", "heroGallery": []map[string]string{}, "headerHeight": "compact"},
	}, 200)
	for _, want := range []string{`data-layout="1060"`, `data-picture="left"`, `data-motion="false"`, `data-height="compact"`, "hero-spring.webp"} {
		if !strings.Contains(compact, want) {
			t.Fatalf("compact preview missing %q", want)
		}
	}
	page("/", `data-layout="800"`)
	admin("PUT", "/admin/api/themes/"+theme+"/settings", map[string]any{"revision": state.Revision, "values": map[string]any{
		"notice":      notice,
		"bio":         "住在海边的人，喜欢电车、胶片和慢慢写的字。",
		"scrollHint":  "往下看看",
		"featureMode": "manual",
		"showReward":  true, "rewardWechat": "images/avatar.webp", "rewardAlipay": "images/favicon.png",
		"rewardText": "演示占位图，非收款码", "rewardLink": "/pages/about",
		"heroMode": "sequence", "heroOverlay": "dots",
		"heroGallery": []map[string]string{
			{"image": "images/hero-spring.webp", "mobile": "images/hero-night.webp", "caption": "春日"},
			{"image": "images/hero-sea.webp", "caption": "海岸"},
		},
		"features": []map[string]string{
			{"title": "手排推荐一", "description": "手动填写的聚焦卡片", "image": "images/hero-sea.webp", "link": "/archives"},
			{"title": "手排推荐二", "description": "第二张卡片", "image": "images/hero-night.webp", "link": "/pages/about"},
		},
		"social": []map[string]string{
			{"label": "GitHub", "link": "https://github.com/", "icon": "github"},
			{"label": "相册", "link": "/archives?tag=精选", "icon": "camera"},
			{"label": "关于我", "link": "/pages/about", "icon": "user"},
		},
	}}, 200)
	manual := page("/", "data-hero-next", "sk-hero-dots", "手排推荐一", "手排推荐二", "/theme-assets/"+theme+"/images/hero-sea.webp")
	if !strings.Contains(manual, "sk-feature-grid") {
		t.Fatal("manual features not rendered")
	}

	if os.Getenv("SAKURA_SERVE") == "1" {
		server := httptest.NewServer(a.Handler())
		defer server.Close()
		done := make(chan os.Signal, 1)
		signal.Notify(done, os.Interrupt, syscall.SIGTERM)
		defer signal.Stop(done)
		stop := filepath.Join(data, "stop")
		fmt.Printf("SAKURA_URL=%s\nSAKURA_POST=%s%s\nSAKURA_COPY=%s\nSAKURA_STOP=%s\nStop within 30 minutes: touch %q\n", server.URL, server.URL, posts[0].URL, root, stop, stop)
		deadline := time.NewTimer(30 * time.Minute)
		defer deadline.Stop()
		tick := time.NewTicker(300 * time.Millisecond)
		defer tick.Stop()
		for {
			select {
			case <-done:
				return
			case <-deadline.C:
				return
			case <-tick.C:
				if _, err := os.Stat(stop); err == nil {
					return
				}
			}
		}
	}

	// Switching themes hides the custom theme and switching back restores it.
	activate("default")
	if strings.Contains(check("/", 200), "sk-card") {
		t.Fatal("inactive theme still visible")
	}
	activate(theme)
	page("/", "手排推荐一")

	// Unpublishing removes the article from lists, search, adjacent posts and the public URL.
	admin("PUT", "/admin/api/publication", map[string]any{"path": "story-01.md", "enabled": false}, 200)
	after := page("/", entries[1].title)
	if strings.Contains(after, posts[0].URL) {
		t.Fatal("withdrawn article remains on home")
	}
	check(posts[0].URL, 404, "data-ob-page")
	if strings.Contains(check("/api/search?q="+url.QueryEscape("平交道的铃声"), 200), posts[0].URL) {
		t.Fatal("withdrawn article remains in search")
	}
	check(posts[1].URL, 200, "sk-post-banner")
	if strings.Contains(check(posts[1].URL, 200), "乘着江之电") {
		t.Fatal("withdrawn article remains in adjacent navigation")
	}
}
