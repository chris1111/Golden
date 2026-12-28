/* Install macOS Golden Gate: Golden's installer window, opened from the Recovery on the Golden USB stick.
 *
 * It lists the disks (golden_disks.py, with the same rules as the engine), asks once, then runs the stick's own
 * "install" command and shows its progress. The engine erases, installs and checks; this window only shows it.
 *
 * Window > Installer Log shows the log as it grows. Everything is kept in the stick's "logs" folder, and collected in one
 * file there, Golden-Install-Logs.zip, when the installation ends.
 *
 *   GOLDEN_STICK=FOLDER   use FOLDER as the stick (tests)
 *   --pictures FOLDER     draw every screen with made-up disks into FOLDER and quit: no stick, no disk, no installation
 */
#import <AppKit/AppKit.h>
#include <stdlib.h>
#include <unistd.h>
#ifndef GNUSTEP
#import <IOKit/ps/IOPowerSources.h>
#import <IOKit/pwr_mgt/IOPMLib.h>
#define PNG NSBitmapImageFileTypePNG
#else
#define PNG NSPNGFileType
#endif

#define WIDTH 760
#define HEIGHT 580
#define TITLE @"macOS Golden Gate"

enum Page { LOOKING, CHOOSE, CONFIRM, INSTALLING, DONE, FAILED, NO_STICK };

/* The engine's steps in order: its words, ours, and how long each takes in seconds on an EliteBook 840 G4. */
static const struct { const char *engine, *shown; double seconds; } STEPS[] = {
    {"check the USB installer", "Checking the installer", 215},
    {"", "Preparing", 32},
    {"copy the installer's tools", "Preparing", 12},
    {"GPT partition map", "Erasing the disk", 6},
    {"the System volume", "Copying macOS", 550},
    {"Data, Preboot, Recovery", "Copying macOS", 10},
    {"Tahoe's Intel drivers", "Adding the Intel drivers", 43},
    {"Intel boot files", "Writing the EFI", 13},
    {"OCLP's legacy hardware", "Adding the Intel drivers", 23},
    {"kernel collections linked", "Linking the kernel", 27},
    {"build the shared cache", "Building the system libraries", 900},
    {"hao, which runs ARM-only apps", "Adding the runtime", 240},
    {"recipe ", "Adding the graphics", 60},
    {"Intel identities", "Finishing the system", 120},
    {"update Preboot", "Sealing the system", 65},
    {"settings, caches", "Writing the settings", 60},
    {"unmount the new volumes", "Finishing", 10},
};
#define COUNT (int)(sizeof STEPS / sizeof *STEPS)

@interface Golden : NSView
{
    enum Page page;
    NSString *stick, *message, *detail;
    NSArray *disks;
    int chosen, step, pressed;
    NSTask *task;
    NSMutableData *pending;
    NSString *problem;
    BOOL finished;
    NSTimeInterval stepStarted;
    int countdown;
    NSImage *icon, *drive;
    NSMutableArray *places;     /* what can be clicked: {rect, name} */
    NSFileHandle *journal;      /* the window's own log on the stick */
    NSWindow *logWindow;
    NSTextView *logText;
    NSMutableString *lines;     /* the log in words */
    NSString *engineLog;        /* the engine's file, shown after them */
    unsigned long long shown;   /* what of it is already in the log window */
}
- (void)look:(id)sender;
- (void)showLog:(id)sender;
@end

static NSColor *gray(double white, double alpha) { return [NSColor colorWithCalibratedWhite:white alpha:alpha]; }
static NSColor *rgb(int hex) {
    return [NSColor colorWithCalibratedRed:(hex >> 16 & 255) / 255. green:(hex >> 8 & 255) / 255. blue:(hex & 255) / 255. alpha:1];
}

static NSString *size(double bytes) { return [NSString stringWithFormat:@"%.1f GB", bytes / 1e9]; }

@implementation Golden

- (id)initWithFrame:(NSRect)frame {
    if ((self = [super initWithFrame:frame])) {
        NSBundle *bundle = [NSBundle mainBundle];
        icon = [[NSImage alloc] initWithContentsOfFile:[bundle pathForResource:@"GoldenGate" ofType:@"png"]];
        drive = [[NSImage alloc] initWithContentsOfFile:[bundle pathForResource:@"disk" ofType:@"png"]];
        places = [NSMutableArray new];
        lines = [NSMutableString new];
        page = LOOKING;
        chosen = pressed = -1;
        [NSTimer scheduledTimerWithTimeInterval:0.5 target:self selector:@selector(tick:) userInfo:nil repeats:YES];
    }
    return self;
}

- (BOOL)isFlipped { return YES; }
- (BOOL)acceptsFirstResponder { return YES; }
- (BOOL)acceptsFirstMouse:(NSEvent *)event { return YES; }
- (BOOL)busy { return page == INSTALLING; }

- (void)go:(enum Page)next {
    page = next;
    [self setNeedsDisplay:YES];
}

/* ---- the log */

- (NSString *)now:(NSString *)format {
    NSDateFormatter *how = [[NSDateFormatter new] autorelease];
    [how setDateFormat:format];
    return [how stringFromDate:[NSDate date]];
}

- (void)openJournal {
    if (journal || !stick) return;
    NSString *folder = [stick stringByAppendingPathComponent:@"logs"];
    NSString *path = [folder stringByAppendingPathComponent:
                      [NSString stringWithFormat:@"golden-installer-%@.log", [self now:@"yyyyMMdd-HHmmss"]]];
    [[NSFileManager defaultManager] createDirectoryAtPath:folder withIntermediateDirectories:YES attributes:nil error:NULL];
    [[NSFileManager defaultManager] createFileAtPath:path contents:[NSData data] attributes:nil];
    journal = [[NSFileHandle fileHandleForWritingAtPath:path] retain];
}

- (void)keep:(NSData *)data {       /* in the file only; the stick can be pulled out: that never stops the window */
    @try {
        [journal writeData:data];
        [journal writeData:[NSData dataWithBytes:"\n" length:1]];
    } @catch (NSException *error) { }
}

- (void)log:(NSString *)format, ... {
    va_list arguments;
    va_start(arguments, format);
    NSString *text = [[[NSString alloc] initWithFormat:format arguments:arguments] autorelease];
    va_end(arguments);
    NSString *line = [NSString stringWithFormat:@"%@  %@", [self now:@"HH:mm:ss"], text];
    [lines appendFormat:@"%@\n", line];
    [self keep:[line dataUsingEncoding:NSUTF8StringEncoding]];
    [self add:[line stringByAppendingString:@"\n"]];
}

- (void)add:(NSString *)text {
    if (!logText || ![text length]) return;
    NSScrollView *scroll = [logText enclosingScrollView];
    BOOL end = NSMaxY([[scroll contentView] documentVisibleRect]) >= NSHeight([logText frame]) - 40;
    [logText replaceCharactersInRange:NSMakeRange([[logText string] length], 0) withString:text];
    if (end) [logText scrollRangeToVisible:NSMakeRange([[logText string] length], 0)];
}

- (void)readEngine {        /* what the engine wrote since the last time */
    if (!logWindow || ![logWindow isVisible] || !engineLog) return;
    NSFileHandle *file = [NSFileHandle fileHandleForReadingAtPath:engineLog];
    @try {
        unsigned long long size = [file seekToEndOfFile];
        if (size <= shown) return;
        if (size - shown > 200000) shown = size - 200000;
        [file seekToFileOffset:shown];
        NSData *data = [file readDataOfLength:(NSUInteger)(size - shown)];
        const char *bytes = [data bytes];
        NSUInteger length = [data length];
        while (length && bytes[length - 1] != '\n') length--;       /* whole lines */
        NSString *text = [[[NSString alloc] initWithBytes:bytes length:length encoding:NSUTF8StringEncoding] autorelease];
        if (!text) text = [[[NSString alloc] initWithBytes:bytes length:length encoding:NSISOLatin1StringEncoding] autorelease];
        shown += length;
        [self add:text];
    } @catch (NSException *error) { }
}

- (void)showLog:(id)sender {
    if (!logWindow) {
        NSRect frame = NSMakeRect(0, 0, 820, 420);
        logWindow = [[NSWindow alloc] initWithContentRect:frame styleMask:NSTitledWindowMask | NSClosableWindowMask |
                     NSResizableWindowMask backing:NSBackingStoreBuffered defer:NO];
        [logWindow setTitle:@"Installer Log"];
        [logWindow setReleasedWhenClosed:NO];
        NSScrollView *scroll = [[[NSScrollView alloc] initWithFrame:frame] autorelease];
        [scroll setHasVerticalScroller:YES];
        [scroll setAutoresizingMask:NSViewWidthSizable | NSViewHeightSizable];
        logText = [[NSTextView alloc] initWithFrame:NSMakeRect(0, 0, [scroll contentSize].width, [scroll contentSize].height)];
        [logText setEditable:NO];
        [logText setRichText:NO];
        [logText setTextColor:[NSColor textColor]];
        [logText setFont:[NSFont userFixedPitchFontOfSize:11]];
        [logText setMinSize:NSMakeSize(0, [scroll contentSize].height)];
        [logText setMaxSize:NSMakeSize(1e7, 1e7)];
        [logText setVerticallyResizable:YES];
        [logText setHorizontallyResizable:NO];
        [logText setAutoresizingMask:NSViewWidthSizable];
        [[logText textContainer] setWidthTracksTextView:YES];
        [scroll setDocumentView:logText];
        [logWindow setContentView:scroll];
        [logWindow center];
        [self add:lines];
    }
    [logWindow makeKeyAndOrderFront:nil];
    [self readEngine];
}

- (NSString *)python { return [stick stringByAppendingPathComponent:@"kit/py-x86_64/bin/python3.12"]; }

- (void)collectLogs {       /* one file to send */
    NSTask *collect = [self taskWith:[self python] arguments:[NSArray arrayWithObjects:@"-I", @"-B",
                       [stick stringByAppendingPathComponent:@"hao/tools/golden/golden_logs.py"], stick, nil]];
    [collect setStandardOutput:[NSFileHandle fileHandleWithNullDevice]];
    [collect setStandardError:[NSFileHandle fileHandleWithNullDevice]];
    @try {
        [journal synchronizeFile];
        [collect launch];
        [collect waitUntilExit];
    } @catch (NSException *error) { }
    sync();
}

/* ---- the stick and its disks */

- (NSString *)findStick {
    NSFileManager *files = [NSFileManager defaultManager];
    NSString *given = [[[NSProcessInfo processInfo] environment] objectForKey:@"GOLDEN_STICK"];
    if (given) return given;
    for (NSString *name in [files contentsOfDirectoryAtPath:@"/Volumes" error:NULL]) {
        NSString *path = [@"/Volumes" stringByAppendingPathComponent:name];
        if ([files fileExistsAtPath:[path stringByAppendingPathComponent:@"stick.json"]] &&
            [files isExecutableFileAtPath:[path stringByAppendingPathComponent:@"install"]])
            return path;
    }
    return nil;
}

- (NSTask *)taskWith:(NSString *)path arguments:(NSArray *)arguments {
    NSMutableDictionary *environment = [[[[NSProcessInfo processInfo] environment] mutableCopy] autorelease];
    NSTask *made = [[NSTask new] autorelease];
    [environment setObject:@"/usr/bin:/bin:/usr/sbin:/sbin:/usr/libexec" forKey:@"PATH"];
    if (![environment objectForKey:@"HOME"]) [environment setObject:@"/var/root" forKey:@"HOME"];
    [environment setObject:@"en_US.UTF-8" forKey:@"LC_ALL"];
    [made setLaunchPath:path];
    [made setArguments:arguments];
    [made setEnvironment:environment];
    [made setCurrentDirectoryPath:@"/"];
    [made setStandardInput:[NSFileHandle fileHandleWithNullDevice]];
    return made;
}

- (void)look:(id)sender {
    [stick release];
    stick = [[self findStick] retain];
    if (!stick) { [self go:NO_STICK]; return; }
    [self openJournal];
    [self log:@"Golden installer, stick %@", stick];
    [self go:LOOKING];
    [self performSelector:@selector(readDisks) withObject:nil afterDelay:0.1];
}

- (void)readDisks {
    NSString *tool = [stick stringByAppendingPathComponent:@"hao/tools/golden/golden_disks.py"];
    NSTask *list = [self taskWith:[self python] arguments:[NSArray arrayWithObjects:@"-I", @"-B", tool, stick, nil]];
    NSPipe *output = [NSPipe pipe];
    NSArray *found = nil;
    [list setStandardOutput:output];
    @try {
        [list launch];
        NSData *data = [[output fileHandleForReading] readDataToEndOfFile];
        [list waitUntilExit];
        if ([data length] && ![list terminationStatus])
            found = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
        if (!found) [self log:@"The disk list stopped (%d)", [list terminationStatus]];
    } @catch (NSException *error) {
        [self log:@"The disk list did not start: %@", [error reason]];
    }
    if (![found isKindOfClass:[NSArray class]]) {
        [self stop:@"The disks could not be read." detail:@"Quit, then open the installer again."];
        return;
    }
    [disks release];
    disks = [found retain];
    chosen = -1;
    int usable = 0;
    for (NSUInteger i = 0; i < [disks count]; i++)
    {
        NSDictionary *one = [disks objectAtIndex:i];
        [self log:@"Disk %@  %@  %@  %@  %@", [one objectForKey:@"disk"], [one objectForKey:@"name"],
            size([[one objectForKey:@"size"] doubleValue]), [one objectForKey:@"holds"], [self refusal:i] ? @"(refused)" : @""];
        if (![self refusal:i]) { usable++; chosen = (int)i; }
    }
    if (usable != 1) chosen = -1;       /* more than one: the choice is made with a click */
    [self go:CHOOSE];
}

- (NSString *)refusal:(NSUInteger)i {
    id why = [[disks objectAtIndex:i] objectForKey:@"refused"];
    return [why isKindOfClass:[NSString class]] ? why : nil;
}

- (NSString *)nameOf:(int)i { return [[disks objectAtIndex:i] objectForKey:@"name"]; }

- (NSString *)power {
#ifndef GNUSTEP
    CFTypeRef info = IOPSCopyPowerSourcesInfo();
    BOOL battery = info && [(NSString *)IOPSGetProvidingPowerSourceType(info) isEqual:@kIOPMBatteryPowerKey];
    if (info) CFRelease(info);
    if (battery) return @"Connect the power adapter: the installation takes a while.";
#endif
    return nil;
}

/* ---- the installation */

- (void)install {
    NSString *disk = [[disks objectAtIndex:chosen] objectForKey:@"disk"];
    NSPipe *output = [NSPipe pipe];
    task = [[self taskWith:@"/bin/sh" arguments:[NSArray arrayWithObjects:[stick stringByAppendingPathComponent:@"install"],
             disk, @"--confirm", @"ERASE", @"--no-restart", @"--log", @"json", nil]] retain];
    [task setStandardOutput:output];
    [task setStandardError:output];
    [self log:@"Erase and install on %@ (%@)", disk, [self nameOf:chosen]];
    [engineLog release];
    engineLog = nil;
    shown = 0;
    [pending release];
    pending = [NSMutableData new];
    [problem release];
    problem = nil;
    finished = NO;
    step = 0;
    stepStarted = [NSDate timeIntervalSinceReferenceDate];
#ifndef GNUSTEP
    static IOPMAssertionID awake;
    if (!awake) IOPMAssertionCreateWithName(kIOPMAssertionTypeNoDisplaySleep, kIOPMAssertionLevelOn,
                                            CFSTR("Installing macOS"), &awake);
#endif
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(read:)
        name:NSFileHandleReadCompletionNotification object:[output fileHandleForReading]];
    @try {
        [task launch];
    } @catch (NSException *error) {
        [self stop:@"The installer did not start." detail:[error reason]];
        return;
    }
    [[output fileHandleForReading] readInBackgroundAndNotify];
    [self go:INSTALLING];
}

- (void)read:(NSNotification *)note {
    NSData *data = [[note userInfo] objectForKey:NSFileHandleNotificationDataItem];
    if (![data length]) {
        [[NSNotificationCenter defaultCenter] removeObserver:self name:NSFileHandleReadCompletionNotification object:[note object]];
        [task waitUntilExit];
        [self ended:[task terminationStatus]];
        return;
    }
    [pending appendData:data];
    const char *bytes = [pending bytes];
    NSUInteger start = 0, length = [pending length];
    for (NSUInteger i = 0; i < length; i++)
        if (bytes[i] == '\n') {
            [self line:[pending subdataWithRange:NSMakeRange(start, i - start)]];
            start = i + 1;
        }
    [pending replaceBytesInRange:NSMakeRange(0, start) withBytes:NULL length:0];
    [[note object] readInBackgroundAndNotify];
}

- (void)line:(NSData *)data {
    [self keep:data];
    if (![data length] || *(const char *)[data bytes] != '{') return;
    NSDictionary *event = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
    if (![event isKindOfClass:[NSDictionary class]]) return;
    NSString *kind = [event objectForKey:@"ev"], *text = [event objectForKey:@"text"];
    if ([kind isEqual:@"task.start"] && [text isKindOfClass:[NSString class]]) {
        for (int i = step; i < COUNT; i++)
            if (*STEPS[i].engine && [text rangeOfString:[NSString stringWithUTF8String:STEPS[i].engine]].location != NSNotFound) {
                [self enter:i];
                break;
            }
    } else if ([kind isEqual:@"backend"] && [[event objectForKey:@"log"] isKindOfClass:[NSString class]]) {
        [engineLog release];
        engineLog = [[event objectForKey:@"log"] copy];
        shown = 0;
        [self log:@"Details in %@", engineLog];
    } else if ([kind isEqual:@"confirmed"]) {
        [self enter:1];
    } else if ([kind isEqual:@"run.end"]) {
        finished = [[event objectForKey:@"ok"] boolValue];
        if (!finished) {
            id what = [event objectForKey:@"what"], cause = [event objectForKey:@"cause"];
            [problem release];
            problem = [([cause isKindOfClass:[NSString class]] ? cause : what) copy];
        }
    }
}

- (void)enter:(int)next {
    if (next == step) return;
    [self log:@"%s", STEPS[next].shown];
    step = next;
    stepStarted = [NSDate timeIntervalSinceReferenceDate];
    [self setNeedsDisplay:YES];
}

- (void)ended:(int)status {
    [task release];
    task = nil;
    [self readEngine];
    [self log:status == 0 && finished ? @"Installed" : @"Stopped (%d): %@", status, problem];
    [self collectLogs];
    if (status == 0 && finished) {
        countdown = 40;     /* half seconds */
        [self go:DONE];
    } else
        [self stop:@"The installation did not finish." detail:problem ? problem :
            [NSString stringWithFormat:@"The installer stopped (%d).", status]];
}

- (void)stop:(NSString *)what detail:(NSString *)why {
    [message release];
    [detail release];
    message = [what copy];
    detail = [why copy];
    [self go:FAILED];
}

- (double)progress {        /* 0 to 1, and the seconds left in LEFT */
    double all = 0, before = 0, within = MIN([NSDate timeIntervalSinceReferenceDate] - stepStarted, STEPS[step].seconds * .97);
    for (int i = 0; i < COUNT; i++) {
        all += STEPS[i].seconds;
        if (i < step) before += STEPS[i].seconds;
    }
    return (before + within) / all;
}

- (NSString *)left {
    double all = 0;
    for (int i = 0; i < COUNT; i++) all += STEPS[i].seconds;
    int minutes = (int)ceil(all * (1 - [self progress]) / 60);
    return minutes > 1 ? [NSString stringWithFormat:@"about %d minutes remaining", minutes] : @"less than a minute remaining";
}

- (void)tick:(NSTimer *)timer {
    if (page == INSTALLING) { [self setNeedsDisplay:YES]; [self readEngine]; }
    if (page == DONE) {
        if (--countdown == 0) [self act:@"Restart"];
        [self setNeedsDisplay:YES];
    }
    if (page == NO_STICK && [self findStick]) [self look:nil];
}

/* ---- drawing */

- (void)text:(NSString *)text at:(double)y size:(double)points bold:(BOOL)bold color:(NSColor *)color in:(NSRect)box {
    NSMutableParagraphStyle *style = [[NSMutableParagraphStyle new] autorelease];
    [style setAlignment:NSCenterTextAlignment];
    NSFont *font = bold ? [NSFont boldSystemFontOfSize:points] : [NSFont systemFontOfSize:points];
    [text drawInRect:NSMakeRect(box.origin.x, y, box.size.width, box.size.height)
      withAttributes:[NSDictionary dictionaryWithObjectsAndKeys:font, NSFontAttributeName, color, NSForegroundColorAttributeName,
                      style, NSParagraphStyleAttributeName, nil]];
}

- (void)center:(NSString *)text at:(double)y size:(double)points bold:(BOOL)bold alpha:(double)alpha {
    [self text:text at:y size:points bold:bold color:gray(.97, alpha) in:NSMakeRect(70, 0, WIDTH - 140, 90)];
}

- (void)picture:(NSImage *)image in:(NSRect)box alpha:(double)alpha {
    [image drawInRect:box fromRect:NSZeroRect operation:NSCompositeSourceOver fraction:alpha respectFlipped:YES hints:nil];
}

- (void)round:(NSRect)box by:(double)radius fill:(NSColor *)fill line:(NSColor *)line {
    NSBezierPath *path = [NSBezierPath bezierPathWithRoundedRect:box xRadius:radius yRadius:radius];
    if (fill) { [fill setFill]; [path fill]; }
    if (line) { [line setStroke]; [path setLineWidth:1.5]; [path stroke]; }
}

- (void)place:(NSRect)box name:(NSString *)name {
    [places addObject:[NSArray arrayWithObjects:[NSValue valueWithRect:box], name, nil]];
}

- (void)buttons:(NSArray *)names main:(NSString *)main enabled:(BOOL)enabled at:(double)y {
    double width = 142, gap = 14, x = (WIDTH - [names count] * width - ([names count] - 1) * gap) / 2;
    for (NSString *name in names) {
        NSRect box = NSMakeRect(x, y, width, 34);
        BOOL first = [name isEqual:main], on = enabled || !first;
        [self round:box by:9 fill:first ? [rgb(0xe8dcc6) colorWithAlphaComponent:on ? 1 : .3] : gray(1, .15) line:nil];
        [self text:name at:y + 8 size:13 bold:first color:first ? [rgb(0x34302f) colorWithAlphaComponent:on ? 1 : .6] : gray(1, .95) in:box];
        if (on) [self place:box name:name];
        x += width + gap;
    }
}

/* more than four disks: small cards on as many rows as needed, so that every disk is on the screen */
- (void)drawManyDisks {
    int count = (int)[disks count], per = count > 8 ? 6 : 4, total = (count + per - 1) / per;
    double gap = 10, width = (WIDTH - 40 - (per - 1) * gap) / per, height = MIN(112, (250 - (total - 1) * gap) / total);
    for (int i = 0; i < count; i++) {
        int inRow = i / per == total - 1 ? count - (total - 1) * per : per;
        double x = (WIDTH - inRow * width - (inRow - 1) * gap) / 2 + (i % per) * (width + gap);
        double y = 254 + (i / per) * (height + gap), step = MIN(24, height / 4);
        NSString *why = [self refusal:i];
        NSRect box = NSMakeRect(x, y, width, height);
        double alpha = why ? .4 : 1;
        [self round:box by:10 fill:gray(1, i == chosen ? .16 : .06) line:i == chosen ? rgb(0xe6d9c2) : nil];
        NSRect line = NSMakeRect(x + 4, 0, width - 8, step);
        [self text:[self nameOf:i] at:y + 6 size:12 bold:YES color:gray(1, alpha) in:line];
        [self text:size([[[disks objectAtIndex:i] objectForKey:@"size"] doubleValue]) at:y + 6 + step size:11 bold:NO color:gray(1, alpha * .8) in:line];
        line.size.height = MAX(14, height - 8 - 2 * step);
        [self text:why ? why : [[disks objectAtIndex:i] objectForKey:@"holds"] at:y + 6 + 2 * step size:11 bold:NO color:gray(1, alpha * .8) in:line];
        if (!why) [self place:box name:[NSString stringWithFormat:@"%d", i]];
    }
}

- (void)drawDisks {
    int count = (int)[disks count];
    if (count > 4) { [self drawManyDisks]; return; }
    double width = 176, gap = 14, x = (WIDTH - count * width - (count - 1) * gap) / 2, y = 268;
    for (int i = 0; i < count; i++, x += width + gap) {
        NSString *why = [self refusal:i];
        NSRect box = NSMakeRect(x, y, width, 206);
        double alpha = why ? .4 : 1;
        if (i == chosen) [self round:box by:14 fill:gray(1, .12) line:rgb(0xe6d9c2)];
        [self picture:drive in:NSMakeRect(x + width / 2 - 41, y + 14, 82, 100) alpha:alpha];
        NSRect line = NSMakeRect(x + 6, 0, width - 12, 20);
        [self text:[self nameOf:i] at:y + 124 size:14 bold:YES color:gray(1, alpha) in:line];
        [self text:size([[[disks objectAtIndex:i] objectForKey:@"size"] doubleValue]) at:y + 146 size:12 bold:NO color:gray(1, alpha * .8) in:line];
        line.size.height = 36;
        [self text:why ? why : [[disks objectAtIndex:i] objectForKey:@"holds"] at:y + 163 size:12 bold:NO color:gray(1, alpha * .8) in:line];
        if (!why) [self place:box name:[NSString stringWithFormat:@"%d", i]];
    }
}

- (void)drawRect:(NSRect)dirty {
    [places removeAllObjects];
    NSGradient *back = [[[NSGradient alloc] initWithColors:[NSArray arrayWithObjects:rgb(0x5d5044), rgb(0x4a4344), rgb(0x3c3a45),
                         rgb(0x454a55), nil]] autorelease];
    [back drawInRect:[self bounds] angle:60];
    [self text:@"Install macOS Golden Gate" at:9 size:13 bold:YES color:gray(1, .7) in:NSMakeRect(0, 0, WIDTH, 20)];

    if (page == CHOOSE || page == CONFIRM) {
        [self picture:icon in:NSMakeRect(WIDTH / 2 - 54, 44, 108, 108) alpha:1];
        [self center:TITLE at:164 size:25 bold:YES alpha:1];
        BOOL any = NO;
        for (NSUInteger i = 0; i < [disks count]; i++) any |= ![self refusal:i];
        NSString *power = [self power];
        [self center:any ? @"Select the disk where you want to install macOS." : @"No disk here can be erased." at:203 size:14 bold:NO alpha:.85];
        [self center:power ? power : any ? @"Everything on it will be erased." : @"Golden never erases a disk with files on it."
                  at:224 size:14 bold:NO alpha:.85];
        [self drawDisks];
        [self buttons:[NSArray arrayWithObjects:@"Quit", any ? @"Install" : @"Look Again", nil] main:any ? @"Install" : @"Look Again"
              enabled:!any || chosen >= 0 at:HEIGHT - 60];
        if (page == CONFIRM) {
            [places removeAllObjects];
            [gray(0, .5) setFill];
            NSRectFillUsingOperation([self bounds], NSCompositeSourceOver);
            NSRect sheet = NSMakeRect(WIDTH / 2 - 210, 150, 420, 250);
            [self round:sheet by:16 fill:rgb(0x4b4649) line:gray(1, .16)];
            [self picture:drive in:NSMakeRect(WIDTH / 2 - 27, 170, 54, 66) alpha:1];
            NSRect line = NSMakeRect(sheet.origin.x + 24, 0, sheet.size.width - 48, 44);
            [self text:[NSString stringWithFormat:@"Erase “%@”?", [self nameOf:chosen]] at:252 size:18 bold:YES color:gray(1, 1) in:line];
            [self text:@"Everything on this disk will be permanently erased, then macOS Golden Gate will be installed on it."
                    at:284 size:13 bold:NO color:gray(1, .85) in:line];
            [self buttons:[NSArray arrayWithObjects:@"Cancel", @"Erase and Install", nil] main:@"Erase and Install" enabled:YES at:346];
        }
        return;
    }

    [self picture:icon in:NSMakeRect(WIDTH / 2 - 76, 112, 152, 152) alpha:1];
    if (page == LOOKING) {
        [self center:TITLE at:286 size:25 bold:YES alpha:1];
        [self center:@"Looking for disks..." at:326 size:14 bold:NO alpha:.85];
    } else if (page == NO_STICK) {
        [self center:TITLE at:286 size:25 bold:YES alpha:1];
        [self center:@"Connect the Golden USB stick." at:326 size:14 bold:NO alpha:.85];
        [self buttons:[NSArray arrayWithObject:@"Quit"] main:nil enabled:YES at:HEIGHT - 60];
    } else if (page == INSTALLING) {
        [self center:TITLE at:286 size:25 bold:YES alpha:1];
        [self center:[NSString stringWithFormat:@"macOS will be installed on “%@”.", [self nameOf:chosen]] at:326 size:14 bold:NO alpha:.85];
        NSRect bar = NSMakeRect(WIDTH / 2 - 240, 376, 480, 8), done = bar;
        [self round:bar by:4 fill:gray(1, .16) line:nil];
        done.size.width = MAX(8, 480 * [self progress]);
        [self round:done by:4 fill:rgb(0xeaddc6) line:nil];
        [self center:[NSString stringWithFormat:@"%s  ·  %@", STEPS[step].shown, [self left]] at:398 size:14 bold:NO alpha:.85];
        [self buttons:[NSArray arrayWithObject:@"Show Log"] main:nil enabled:YES at:HEIGHT - 60];
    } else if (page == DONE) {
        [self center:@"macOS Golden Gate is installed" at:286 size:25 bold:YES alpha:1];
        [self center:[NSString stringWithFormat:@"Restarting in %d seconds. In the boot menu, choose “%@”.", (countdown + 1) / 2, [self nameOf:chosen]]
                  at:326 size:14 bold:NO alpha:.85];
        [self buttons:[NSArray arrayWithObjects:@"Quit", @"Restart", nil] main:@"Restart" enabled:YES at:HEIGHT - 60];
    } else if (page == FAILED) {
        [self center:message at:286 size:22 bold:YES alpha:1];
        [self center:detail at:326 size:13 bold:NO alpha:.85];
        [self center:@"Everything is in Golden-Install-Logs.zip, in the “logs” folder of the USB stick." at:430 size:13 bold:NO alpha:.85];
        [self buttons:[NSArray arrayWithObjects:@"Quit", @"Show Log", @"Try Again", nil] main:@"Try Again" enabled:YES at:HEIGHT - 60];
    }
}

/* ---- every screen as a picture, to see that the window works before it is in the Recovery */

- (BOOL)picturesIn:(NSString *)folder {
    static const struct { enum Page page; const char *name; } SCREENS[] = {
        {CHOOSE, "disk"}, {CONFIRM, "confirm"}, {INSTALLING, "progress"}, {DONE, "done"}, {FAILED, "failed"}, {NO_STICK, "stick"}};
    if (!icon || !drive) return NO;
    disks = [[NSArray arrayWithObjects:
        [NSDictionary dictionaryWithObjectsAndKeys:@"disk0", @"disk", @"KingFast", @"name", [NSNumber numberWithDouble:256060514304.], @"size",
         @"Golden", @"holds", nil],
        [NSDictionary dictionaryWithObjectsAndKeys:@"disk1", @"disk", @"Patriot", @"name", [NSNumber numberWithDouble:512110190592.], @"size",
         @"Tahoe", @"holds", @"Holds “Tahoe”", @"refused", nil], nil] retain];
    chosen = 0;
    message = @"The installation did not finish.";
    detail = @"This is only a picture.";
    countdown = 40;
    for (int i = 0; i < (int)(sizeof SCREENS / sizeof *SCREENS); i++) {
        page = SCREENS[i].page;
        step = page == INSTALLING ? 9 : 0;
        stepStarted = [NSDate timeIntervalSinceReferenceDate];
        NSBitmapImageRep *drawn = [self bitmapImageRepForCachingDisplayInRect:[self bounds]];
        [self cacheDisplayInRect:[self bounds] toBitmapImageRep:drawn];
        NSData *png = [drawn representationUsingType:PNG properties:[NSDictionary dictionary]];
        if (![png length] || ![png writeToFile:[folder stringByAppendingPathComponent:
                [NSString stringWithFormat:@"installer-%s.png", SCREENS[i].name]] atomically:YES])
            return NO;
    }
    return YES;
}

/* ---- the mouse and the keyboard */

- (void)act:(NSString *)name {
    if ([name isEqual:@"Quit"]) [NSApp terminate:nil];
    else if ([name isEqual:@"Install"]) [self go:CONFIRM];
    else if ([name isEqual:@"Cancel"]) [self go:CHOOSE];
    else if ([name isEqual:@"Erase and Install"]) [self install];
    else if ([name isEqual:@"Show Log"]) [self showLog:nil];
    else if ([name isEqual:@"Try Again"] || [name isEqual:@"Look Again"]) [self look:nil];
    else if ([name isEqual:@"Restart"]) {
        countdown = 0;
        [[self taskWith:@"/sbin/shutdown" arguments:[NSArray arrayWithObjects:@"-r", @"now", nil]] launch];
    } else {
        chosen = [name intValue];
        [self setNeedsDisplay:YES];
    }
}

- (int)placeAt:(NSEvent *)event {
    NSPoint point = [self convertPoint:[event locationInWindow] fromView:nil];
    for (int i = 0; i < (int)[places count]; i++)
        if (NSPointInRect(point, [[[places objectAtIndex:i] objectAtIndex:0] rectValue])) return i;
    return -1;
}

- (void)mouseDown:(NSEvent *)event { pressed = [self placeAt:event]; }

- (void)mouseUp:(NSEvent *)event {
    int at = [self placeAt:event];
    if (at >= 0 && at == pressed) [self act:[[[[places objectAtIndex:at] objectAtIndex:1] retain] autorelease]];
    pressed = -1;
}

- (BOOL)offers:(NSString *)name {
    for (NSArray *place in places) if ([[place objectAtIndex:1] isEqual:name]) return YES;
    return NO;
}

- (void)keyDown:(NSEvent *)event {
    unichar key = [[event characters] length] ? [[event characters] characterAtIndex:0] : 0;
    if (key == NSLeftArrowFunctionKey || key == NSRightArrowFunctionKey) {
        int way = key == NSLeftArrowFunctionKey ? -1 : 1, count = (int)[disks count];
        if (page != CHOOSE) return;
        for (int i = chosen < 0 && way < 0 ? count - 1 : chosen + way; i >= 0 && i < count; i += way)
            if (![self refusal:i]) { chosen = i; [self setNeedsDisplay:YES]; break; }
    } else if (key == 27 && page == CONFIRM) [self act:@"Cancel"];
    else if (key == '\r' || key == 3)        /* Return never erases: that takes a click */
        for (NSString *name in [NSArray arrayWithObjects:@"Install", @"Look Again", @"Try Again", @"Restart", nil])
            if ([self offers:name]) { [self act:name]; break; }
}
@end

@interface Delegate : NSObject
{ NSWindow *window; Golden *view; }
@end

@implementation Delegate
- (void)applicationDidFinishLaunching:(NSNotification *)note {
    NSRect frame = NSMakeRect(0, 0, WIDTH, HEIGHT);
    NSUInteger style = NSTitledWindowMask;
#ifndef GNUSTEP
    style |= NSWindowStyleMaskFullSizeContentView;
#endif
    window = [[NSWindow alloc] initWithContentRect:frame styleMask:style backing:NSBackingStoreBuffered defer:NO];
#ifndef GNUSTEP
    [window setTitlebarAppearsTransparent:YES];
    [window setTitleVisibility:NSWindowTitleHidden];
    [window setMovableByWindowBackground:YES];
#endif
    [window setTitle:@"Install macOS Golden Gate"];
    view = [[Golden alloc] initWithFrame:frame];
    [window setContentView:view];
    NSArray *words = [[NSProcessInfo processInfo] arguments];
    if ([words count] == 3 && [[words objectAtIndex:1] isEqual:@"--pictures"]) {
        @try {
            exit([view picturesIn:[words objectAtIndex:2]] ? 0 : 1);
        } @catch (NSException *error) {
            fprintf(stderr, "%s\n", [[error description] UTF8String]);
            exit(1);
        }
    }
    [window makeFirstResponder:view];
    [window center];
    [window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    NSMenu *windows = [[[NSMenu alloc] initWithTitle:@"Window"] autorelease];
    NSMenuItem *top = [[[NSMenuItem alloc] initWithTitle:@"Window" action:NULL keyEquivalent:@""] autorelease];
    [[windows addItemWithTitle:@"Installer Log" action:@selector(showLog:) keyEquivalent:@"l"] setTarget:view];
    [[NSApp mainMenu] addItem:top];
    [[NSApp mainMenu] setSubmenu:windows forItem:top];
    [view look:nil];
}
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)app {
    if (![view busy]) return NSTerminateNow;
    NSBeep();       /* the disk is being written */
    return NSTerminateCancel;
}
@end

int main(void) {
    NSAutoreleasePool *pool = [NSAutoreleasePool new];
    [NSApplication sharedApplication];
#ifndef GNUSTEP
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
#endif
    NSMenu *bar = [[NSMenu new] autorelease], *menu = [[NSMenu new] autorelease];
    NSMenuItem *top = [[NSMenuItem new] autorelease];
    [menu addItemWithTitle:@"Quit Install macOS Golden Gate" action:@selector(terminate:) keyEquivalent:@"q"];
    [bar addItem:top];
    [bar setSubmenu:menu forItem:top];
    [NSApp setMainMenu:bar];
    [NSApp setDelegate:(id)[Delegate new]];
    [NSApp run];
    [pool release];
    return 0;
}
