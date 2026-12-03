// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_window.h"

#include "core/cached_webview_availability.h"
#include "base/unique_qptr.h"
#include "ui/rp_widget.h"
#include "ui/widgets/separate_panel.h"
#include "webview/webview_embed.h"
#include "webview/webview_interface.h"
#include "window/window_session_controller.h"
#include "yukogram/yukogram_brain.h"
#include "styles/style_layers.h"
#include "styles/style_widgets.h"

#include <QtCore/QUrl>
#include <QtGui/QDesktopServices>

namespace Yukogram {
namespace {

constexpr auto kWindowWidth = 1180;
constexpr auto kWindowHeight = 780;

class BrainWindow final {
public:
	BrainWindow(const QString &url, Fn<void()> closeRequested);
	~BrainWindow();

	void activate();

private:
	std::unique_ptr<Ui::SeparatePanel> _panel;
	std::unique_ptr<Webview::Window> _webview;
	rpl::lifetime _lifetime;

};

BrainWindow::BrainWindow(const QString &url, Fn<void()> closeRequested)
: _panel(std::make_unique<Ui::SeparatePanel>()) {
	const auto panel = _panel.get();
	panel->setWindowFlag(Qt::WindowStaysOnTopHint, false);
	panel->setTitle(rpl::single(QString::fromUtf8("Yukogram")));
	panel->setInnerSize(QSize(kWindowWidth, kWindowHeight), true);
	panel->showInner(base::make_unique_q<Ui::RpWidget>(panel));
	panel->closeRequests(
	) | rpl::on_next(closeRequested, _lifetime);

	const auto body = panel->inner();
	_webview = std::make_unique<Webview::Window>(
		body,
		Webview::WindowConfig{ .opaqueBg = st::windowBg->c });
	const auto raw = _webview.get();
	if (!raw->widget()) {
		// WebView could not start: show the same page in the browser.
		_webview = nullptr;
		QDesktopServices::openUrl(QUrl(url));
		crl::on_main(closeRequested);
		return;
	}
	raw->widget()->show();
	body->sizeValue(
	) | rpl::on_next([=](QSize size) {
		if (const auto widget = _webview ? _webview->widget() : nullptr) {
			widget->setGeometry(QRect(QPoint(), size));
		}
	}, body->lifetime());

	// The brain's own pages stay here, anything else opens in the browser.
	raw->setNavigationStartHandler([=](const QString &uri, bool newWindow) {
		if (!newWindow && uri.startsWith(url.left(url.size() - 1))) {
			return true;
		}
		QDesktopServices::openUrl(QUrl(uri));
		return false;
	});
	raw->navigate(url);
	panel->showAndActivate();
}

BrainWindow::~BrainWindow() {
	// The webview goes before the panel: destroying the widget tree destroys
	// the window the webview is attached to.
	_webview = nullptr;
	_panel = nullptr;
}

void BrainWindow::activate() {
	if (_panel) {
		_panel->showAndActivate();
	}
}

[[nodiscard]] std::unique_ptr<BrainWindow> &Current() {
	static auto result = std::unique_ptr<BrainWindow>();
	return result;
}

void Open(const QString &url) {
	const auto &availability = Core::CachedWebviewAvailability();
	if (availability.error != Webview::Available::Error::None) {
		QDesktopServices::openUrl(QUrl(url));
		return;
	}
	if (const auto &current = Current()) {
		current->activate();
		return;
	}
	Current() = std::make_unique<BrainWindow>(url, [] {
		// Not from inside its own handler.
		crl::on_main([] {
			Current() = nullptr;
		});
	});
}

} // namespace

void ShowBrainWindow(not_null<Window::SessionController*> controller) {
	const auto settings = Brain::Instance().settings();
	const auto problem = Brain::LoopbackError(settings.address);
	if (!problem.isEmpty()) {
		controller->showToast(problem);
		return;
	}
	auto base = settings.address.trimmed();
	while (base.endsWith(QLatin1Char('/'))) {
		base.chop(1);
	}
	const auto url = base + QLatin1Char('/');
	// The window itself loads the page and takes the token from it, so the
	// brain only has to be asked whether it is there.
	Brain::Instance().check(settings, crl::guard(controller, [=](CheckResult result) {
		if (!result.ok) {
			controller->showToast(result.text);
			return;
		}
		Open(url);
	}));
}

} // namespace Yukogram
