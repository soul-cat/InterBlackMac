CC = /usr/bin/clang
FLAGS = -arch x86_64 -mmacosx-version-min=14.0 -fobjc-arc -fblocks -Wall -Wextra -Werror -O2
FRAMEWORKS = -framework Foundation -framework CoreML -framework CoreVideo -framework Vision -framework Metal -framework MetalPerformanceShaders
SOURCES = src/main.m src/observer.m src/pool.m
BIN = build/MetalCheck
LIBRARY = build/libICLPooling.a
CONTROLS = build/Controls
REPRO = build/PoolRepro
CONVERSION = build/ConversionCheck
PORT = build/ICLShaderPort.bundle
PORT_BIN = $(PORT)/Contents/MacOS/ICLShaderPort
PORT_LIB = build/libICLPort.a
PORT_HOST = build/PortCheck
PORT_BUILD = build/ICLPortBuild
PORT_OBJECTS = build/ICLPort.o build/ICLDense.o
PYTHON ?= python3

.PHONY: all test test-preheat test-system verify-icl audit-xe port test-port
all: $(BIN)
build/ICLDevice.o: src/ICLDevice.m src/ICLPooling.h
	mkdir -p build
	$(CC) $(FLAGS) -c $< -o $@

$(LIBRARY): src/ICLPooling.m src/ICLPooling.h build/ICLDevice.o
	mkdir -p build
	$(CC) $(FLAGS) -c src/ICLPooling.m -o build/ICLPooling.o
	/usr/bin/ar rcs $@ build/ICLPooling.o build/ICLDevice.o

$(BIN): $(SOURCES) src/observer.h $(LIBRARY)
	$(CC) $(FLAGS) $(SOURCES) $(LIBRARY) $(FRAMEWORKS) -o $@
	codesign --force -s - --identifier local.930qcg.MetalCheck $@

$(CONTROLS): tests/controls.m src/observer.m src/pool.m src/observer.h $(LIBRARY)
	$(CC) $(FLAGS) tests/controls.m src/observer.m src/pool.m $(LIBRARY) $(FRAMEWORKS) -o $@
	codesign --force -s - --identifier local.930qcg.PoolReadback $@

$(REPRO): tests/repro.m src/pool.m src/observer.h
	mkdir -p build
	$(CC) $(FLAGS) tests/repro.m src/pool.m -framework Foundation -framework Metal -framework MetalPerformanceShaders -o $@
	codesign --force -s - --identifier local.930qcg.PoolRepro $@

test-preheat:
	$(PYTHON) -B -m unittest discover -s tests -p test_native_preheat.py
	$(PYTHON) -B -m unittest discover -s tests -p test_compile_activity.py

test-system: test-preheat
	$(PYTHON) -B -m unittest discover -s tests -p test_acceptance.py
	$(PYTHON) -B -m unittest discover -s tests -p test_candidate.py
	$(PYTHON) -B -m unittest discover -s tests -p test_ota_evidence.py

test: $(BIN) $(REPRO) test-system
	codesign --verify --strict $(BIN)
	codesign --verify --strict $(REPRO)
	$(REPRO)
	$(BIN) basic
	$(BIN) pool
	! $(BIN) unknown
	! $(BIN) pool plain adapt verify
	! $(BIN) pool verify

verify-icl: $(BIN)
	$(BIN) pool adapt brief verify
	/usr/sbin/taskpolicy -b $(BIN) preheat adapt brief verify

$(CONVERSION): tests/conversion.m
	mkdir -p build
	$(CC) $(FLAGS) $< -framework Foundation -framework Metal -o $@

audit-xe: $(CONVERSION)
	$(PYTHON) -B tests/audit_xe.py

build/ICLPort.o: src/ICLPort.c src/ICLPort.h
	mkdir -p build
	$(CC) $(filter-out -fobjc-arc,$(FLAGS)) -std=c11 -c $< -o $@

build/ICLDense.o: src/ICLDense.c src/ICLDense.h src/ICLPort.h
	mkdir -p build
	$(CC) $(filter-out -fobjc-arc,$(FLAGS)) -std=c11 -c $< -o $@

$(PORT_LIB): $(PORT_OBJECTS)
	/usr/bin/ar rcs $@ $(PORT_OBJECTS)

$(PORT_BIN): $(PORT_OBJECTS) src/ICLPort.plist
	mkdir -p $(@D)
	cp src/ICLPort.plist $(PORT)/Contents/Info.plist
	$(CC) -bundle -arch x86_64 -mmacosx-version-min=14.0 $(PORT_OBJECTS) -o $@
	codesign --force -s - $(PORT)

$(PORT_HOST): $(SOURCES) src/ICLModule.m src/ICLPort.h src/observer.h build/ICLDevice.o
	$(CC) $(FLAGS) $(SOURCES) src/ICLModule.m build/ICLDevice.o $(FRAMEWORKS) -o $@
	codesign --force -s - --identifier local.930qcg.PortCheck $@

$(PORT_BUILD): tools/icl_msl.c src/ICLPort.h src/ICLDense.h $(PORT_LIB)
	$(CC) $(filter-out -fobjc-arc,$(FLAGS)) -std=c11 $< $(PORT_LIB) -o $@
	codesign --force -s - --identifier local.930qcg.ICLPortBuild $@

port: $(PORT_BIN) $(PORT_HOST) $(PORT_BUILD)
	codesign --verify --strict $(PORT)
	codesign --verify --strict $(PORT_HOST)
	codesign --verify --strict $(PORT_BUILD)

test-port: port
	$(PYTHON) -B tests/verify_port.py

test-system-port:
	$(PYTHON) -B -m unittest discover -s tests -p test_prepare_system_port.py
	sh -n tools/system_port.sh

build/DriverLoad: tests/driver_load.m tests/driver_math.m src/pool.m src/observer.h
	mkdir -p build
	$(CC) $(FLAGS) $< tests/driver_math.m src/pool.m $(FRAMEWORKS) -o $@
	codesign --force -s - --identifier local.930qcg.DriverLoad $@
	codesign --verify --strict $@

build/ICLConfigCheck: tests/driver_load.m tests/driver_config.m tests/driver_math.m src/pool.m src/observer.h
	mkdir -p build
	$(CC) $(FLAGS) -DICL_CONFIG_CHECK $(filter %.m,$^) $(FRAMEWORKS) -o $@
	codesign --force -s - --identifier local.930qcg.ICLConfigCheck $@
	codesign --verify --strict $@
