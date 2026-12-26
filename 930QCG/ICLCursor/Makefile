CC = /usr/bin/clang
CFLAGS = -std=c17 -D_DARWIN_C_SOURCE -Wall -Wextra -Werror -O2 -arch x86_64
PROGRAM = build/ICLCursor
LOGIN_TEST = build/login-test
LAUNCH_AGENT = src/local.930qcg.iclcursor.plist

.PHONY: all test
all: $(PROGRAM)

$(PROGRAM): src/main.c src/policy.h src/login.h | build
	$(CC) $(CFLAGS) $< -framework CoreGraphics -framework CoreFoundation -o $@
	/usr/bin/codesign --force --sign - --identifier local.930qcg.iclcursor $@

$(LOGIN_TEST): tests/login.c src/login.h src/policy.h | build
	$(CC) $(CFLAGS) $< -o $@

build:
	mkdir -p build

test: $(PROGRAM) $(LOGIN_TEST)
	./$(LOGIN_TEST)
	$(CC) $(CFLAGS) tests/policy.c -o build/policy-test
	./build/policy-test
	/usr/bin/plutil -lint $(LAUNCH_AGENT)
	test "$$(/usr/libexec/PlistBuddy -c 'Print :ProcessType' $(LAUNCH_AGENT))" = Interactive
	test "$$(/usr/libexec/PlistBuddy -c 'Print :RunAtLoad' $(LAUNCH_AGENT))" = true
	test "$$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:1' $(LAUNCH_AGENT))" = --login
	test "$$(/usr/libexec/PlistBuddy -c 'Print :LimitLoadToSessionType' $(LAUNCH_AGENT))" = Aqua
	/usr/bin/codesign --verify --strict $(PROGRAM)
	$(PROGRAM) --status
