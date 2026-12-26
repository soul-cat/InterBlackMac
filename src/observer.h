#import <Metal/Metal.h>

void observeDevice(id<MTLDevice> device, BOOL shouldStopEarly, BOOL shouldAdapt);
void printSummary(void);
BOOL verifiedCounts(unsigned expected);
int checkPooling(id<MTLDevice> device);
