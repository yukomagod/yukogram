// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#include "yukogram/yukogram_autostart.h"

#include "yukogram/yukogram_brain.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDir>
#include <QtCore/QEventLoop>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonObject>
#include <QtCore/QProcess>
#include <QtCore/QStandardPaths>
#include <QtCore/QTimer>
#include <QtCore/QUrl>
#include <QtNetwork/QNetworkAccessManager>
#include <QtNetwork/QNetworkReply>
#include <QtNetwork/QNetworkRequest>

namespace Yukogram {
namespace {

constexpr auto kDefaultPort = 8765;
constexpr auto kStopWaitMs = 8000;
constexpr auto kCreateNoWindow = 0x08000000;

QProcess *Started = nullptr;

struct Found {
	QString python;
	QString script;
};

// A root is a folder with app/main.py (or main.py) and runtime/python.exe,
// the same layout as the Yukogram 2.x folder.
[[nodiscard]] Found Look(const QString &root) {
	auto result = Found();
	if (root.isEmpty()) {
		return result;
	}
	const auto dir = QDir(root);
	for (const auto &script : { QStringLiteral("app/main.py"), QStringLiteral("main.py") }) {
		if (QFileInfo::exists(dir.filePath(script))) {
			result.script = QDir::toNativeSeparators(
				QFileInfo(dir.filePath(script)).absoluteFilePath());
			break;
		}
	}
	if (result.script.isEmpty()) {
		return result;
	}
	for (const auto &python : { QStringLiteral("runtime/python.exe"), QStringLiteral("python.exe") }) {
		if (QFileInfo::exists(dir.filePath(python))) {
			result.python = QDir::toNativeSeparators(
				QFileInfo(dir.filePath(python)).absoluteFilePath());
			break;
		}
	}
	return result;
}

[[nodiscard]] Found Locate() {
	const auto exe = QCoreApplication::applicationDirPath();
	const auto local = QStandardPaths::writableLocation(
		QStandardPaths::GenericDataLocation);
	const auto roots = QStringList{
		qEnvironmentVariable("YUKOGRAM_BRAIN"),
		exe + QStringLiteral("/brain"),
		exe,
		exe + QStringLiteral("/../Yukogram"),
		exe + QStringLiteral("/.."),
		local + QStringLiteral("/Yukogram"),
	};
	auto fallback = Found();
	for (const auto &root : roots) {
		auto found = Look(root);
		if (found.script.isEmpty()) {
			continue;
		}
		if (!found.python.isEmpty()) {
			return found;
		}
		if (fallback.script.isEmpty()) {
			fallback = found;
		}
	}
	if (!fallback.script.isEmpty()) {
		// No embedded Python next to the brain: try the one in PATH.
		fallback.python = QStandardPaths::findExecutable(QStringLiteral("python"));
	}
	return fallback;
}

[[nodiscard]] int PortOf(const QString &address) {
	const auto port = QUrl(address.trimmed()).port(kDefaultPort);
	return (port > 0) ? port : kDefaultPort;
}

} // namespace

void StartBrain() {
	if (Started) {
		return;
	}
	const auto settings = Brain::Instance().settings();
	if (!settings.enabled) {
		return;
	}
	if (!Brain::LoopbackError(settings.address).isEmpty()) {
		return; // A brain on another machine: not ours to start.
	}
	const auto found = Locate();
	if (found.script.isEmpty() || found.python.isEmpty()) {
		return;
	}
	const auto port = PortOf(settings.address);

	// Is somebody already there? Then use it as it is.
	Brain::Instance().check(settings, [=](CheckResult result) {
		if (result.ok || Started) {
			return;
		}
		auto process = new QProcess();
		process->setProgram(found.python);
		process->setArguments({
			found.script,
			QStringLiteral("--no-browser"),
			QStringLiteral("--port"),
			QString::number(port),
		});
		process->setWorkingDirectory(QFileInfo(found.script).absolutePath());
		process->setProcessChannelMode(QProcess::SeparateChannels);
		process->setStandardOutputFile(QProcess::nullDevice());
		process->setStandardErrorFile(QProcess::nullDevice());
#ifdef Q_OS_WIN
		process->setCreateProcessArgumentsModifier(
			[](QProcess::CreateProcessArguments *args) {
				args->flags |= kCreateNoWindow;
			});
#endif // Q_OS_WIN
		process->start();
		if (!process->waitForStarted(5000)) {
			delete process;
			return;
		}
		Started = process;
	});
}

void StopBrain() {
	if (!Started) {
		return;
	}
	const auto process = std::exchange(Started, nullptr);
	if (process->state() != QProcess::NotRunning) {
		// A polite stop first: the brain saves what it has.
		auto loop = QEventLoop();
		QObject::connect(
			process,
			QOverload<int, QProcess::ExitStatus>::of(&QProcess::finished),
			&loop,
			[&](int, QProcess::ExitStatus) { loop.quit(); });
		Brain::Instance().post(
			QStringLiteral("/api/quit"),
			QJsonObject(),
			[](ApiResult) {},
			5);
		QTimer::singleShot(kStopWaitMs, &loop, &QEventLoop::quit);
		if (process->state() != QProcess::NotRunning) {
			loop.exec();
		}
		if (process->state() != QProcess::NotRunning) {
			process->kill();
			process->waitForFinished(2000);
		}
	}
	delete process;
}

} // namespace Yukogram
