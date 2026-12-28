/* Golden.app: give it your EFI, choose the computer and the graphics, build, then make the USB stick.
 * It is only the face: golden_efi.py, golden_build.py and golden_usb.py do the work, and their text is shown here.
 * Built and opened by Golden_Build.tool.
 *
 *   --picture FILE    draw the window into FILE and quit
 */
#include <dlfcn.h>
#import <AppKit/AppKit.h>

/* the texts follow the language of the Mac: build/languages/<code>.lproj */
#define L(text) NSLocalizedString(text, nil)

/* A downloaded app that was never moved runs from a hidden read-only copy (App Translocation): find where it really is */
static NSString *realBundlePath(void) {
    NSURL *url = [[NSBundle mainBundle] bundleURL];
    void *security = dlopen("/System/Library/Frameworks/Security.framework/Security", RTLD_LAZY);
    CFURLRef (*original)(CFURLRef, CFErrorRef *) = security ? dlsym(security, "SecTranslocateCreateOriginalPathForURL") : NULL;
    if (original && [[url path] rangeOfString:@"/AppTranslocation/"].location != NSNotFound) {
        CFURLRef real = original((CFURLRef)url, NULL);
        if (real) return [[(NSURL *)real autorelease] path];
    }
    return [url path];
}

static void stopWith(NSString *text) {
    NSAlert *alert = [[[NSAlert alloc] init] autorelease];
    [alert setMessageText:@"Golden"];
    [alert setInformativeText:text];
    [NSApp activateIgnoringOtherApps:YES];
    [alert runModal];
    exit(1);
}


@interface Drop : NSView
{ @public NSString *path; id target; NSString *note; }
@end

@implementation Drop
- (id)initWithFrame:(NSRect)frame {
    if ((self = [super initWithFrame:frame])) [self registerForDraggedTypes:[NSArray arrayWithObject:NSPasteboardTypeFileURL]];
    return self;
}
- (void)drawRect:(NSRect)dirty {
    NSBezierPath *line = [NSBezierPath bezierPathWithRoundedRect:NSInsetRect([self bounds], 2, 2) xRadius:12 yRadius:12];
    CGFloat dash[] = {6, 4};
    if (!path) [line setLineDash:dash count:2 phase:0];
    [line setLineWidth:2];
    [(path ? [NSColor systemGreenColor] : [NSColor tertiaryLabelColor]) setStroke];
    [line stroke];
    NSString *text = path ? [path stringByAbbreviatingWithTildeInPath] : note ? note : L(@"Drop your EFI here (folder or .zip), or click to choose it");
    NSMutableParagraphStyle *style = [[NSMutableParagraphStyle new] autorelease];
    [style setAlignment:NSTextAlignmentCenter];
    [style setLineBreakMode:path ? NSLineBreakByTruncatingMiddle : NSLineBreakByWordWrapping];
    NSRect box = NSMakeRect(14, 0, [self bounds].size.width - 28, path ? 20 : 36);
    box.origin.y = ([self bounds].size.height - box.size.height) / 2;
    [text drawInRect:box
      withAttributes:[NSDictionary dictionaryWithObjectsAndKeys:[NSFont systemFontOfSize:13], NSFontAttributeName,
                      [NSColor labelColor], NSForegroundColorAttributeName, style, NSParagraphStyleAttributeName, nil]];
}
- (NSDragOperation)draggingEntered:(id<NSDraggingInfo>)info { return NSDragOperationCopy; }
- (BOOL)performDragOperation:(id<NSDraggingInfo>)info {
    NSURL *url = [NSURL URLFromPasteboard:[info draggingPasteboard]];
    if (!url) return NO;
    [target performSelector:@selector(give:) withObject:[url path]];
    return YES;
}
- (void)mouseUp:(NSEvent *)event {
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    [panel setCanChooseDirectories:YES];
    [panel setCanChooseFiles:YES];
    [panel setMessage:L(@"Choose your EFI folder, or a .zip of it")];
    if ([panel runModal] == NSModalResponseOK) [target performSelector:@selector(give:) withObject:[[panel URL] path]];
}
@end

@interface Golden : NSObject <NSApplicationDelegate, NSWindowDelegate>
{
    NSString *folder, *python;
    NSWindow *window;
    Drop *drop;
    NSSegmentedControl *computer;
    NSPopUpButton *graphics;
    NSButton *build, *usb;
    NSTextField *status;
    NSProgressIndicator *bar;
    NSTextView *log;
    NSTask *task;
    BOOL built;
}
- (void)give:(NSString *)path;
@end

@implementation Golden

- (NSTextField *)label:(NSString *)text at:(NSRect)box size:(double)size bold:(BOOL)bold {
    NSTextField *field = [[[NSTextField alloc] initWithFrame:box] autorelease];
    [field setStringValue:text];
    [field setBezeled:NO];
    [field setDrawsBackground:NO];
    [field setEditable:NO];
    [field setSelectable:NO];
    [field setFont:bold ? [NSFont boldSystemFontOfSize:size] : [NSFont systemFontOfSize:size]];
    [[window contentView] addSubview:field];
    return field;
}

- (NSButton *)button:(NSString *)title at:(NSRect)box action:(SEL)action {
    NSButton *button = [[[NSButton alloc] initWithFrame:box] autorelease];
    [button setTitle:title];
    [button setBezelStyle:NSBezelStyleRounded];
    [button setTarget:self];
    [button setAction:action];
    [[window contentView] addSubview:button];
    return button;
}

- (void)applicationDidFinishLaunching:(NSNotification *)note {
    NSDictionary *told = [NSDictionary dictionaryWithContentsOfFile:[[NSBundle mainBundle] pathForResource:@"golden" ofType:@"plist"]];
    folder = [[told objectForKey:@"folder"] retain];
    python = [[told objectForKey:@"python"] retain];
    if (!folder) folder = [[realBundlePath() stringByDeletingLastPathComponent] retain];
    if (!python) python = [@"/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14" retain];
    if (![[NSFileManager defaultManager] fileExistsAtPath:[folder stringByAppendingPathComponent:@"build/golden_efi.py"]])
        stopWith(L(@"Keep Golden.app inside the Golden folder. Move the app out and back with the Finder, then open it again."));
    if (![[NSFileManager defaultManager] isExecutableFileAtPath:python])
        stopWith(L(@"Install Python 3.14 from python.org, then open Golden again."));
    window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 720, 640) styleMask:NSWindowStyleMaskTitled |
              NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable backing:NSBackingStoreBuffered defer:NO];
    [window setTitle:@"Golden"];
    [window setDelegate:self];
    [window setReleasedWhenClosed:NO];

    NSImageView *icon = [[[NSImageView alloc] initWithFrame:NSMakeRect(24, 556, 64, 64)] autorelease];
    [icon setImage:[NSApp applicationIconImage]];
    [[window contentView] addSubview:icon];
    [self label:@"Golden" at:NSMakeRect(100, 584, 400, 34) size:26 bold:YES];
    [self label:L(@"macOS Golden Gate installer for your Intel computer") at:NSMakeRect(102, 564, 500, 18) size:12 bold:NO];

    drop = [[[Drop alloc] initWithFrame:NSMakeRect(24, 468, 672, 76)] autorelease];
    drop->target = self;
    [[window contentView] addSubview:drop];
    [self label:L(@"Your EFI must already start macOS on this computer. It is only read: Golden works on a copy.")
             at:NSMakeRect(26, 434, 670, 30) size:11 bold:NO];

    [self label:L(@"Computer") at:NSMakeRect(24, 408, 118, 20) size:13 bold:YES];
    computer = [[[NSSegmentedControl alloc] initWithFrame:NSMakeRect(150, 404, 240, 28)] autorelease];
    [computer setSegmentCount:2];
    [computer setLabel:@"PC" forSegment:0];
    [computer setLabel:L(@"Laptop") forSegment:1];
    [computer setWidth:110 forSegment:0];
    [computer setWidth:110 forSegment:1];
    [computer setTarget:self];
    [computer setAction:@selector(changed:)];
    [[window contentView] addSubview:computer];

    [self label:L(@"Graphics") at:NSMakeRect(24, 372, 118, 20) size:13 bold:YES];
    graphics = [[[NSPopUpButton alloc] initWithFrame:NSMakeRect(148, 367, 390, 28) pullsDown:NO] autorelease];
    [[graphics menu] setAutoenablesItems:NO];
    NSArray *choices = [NSArray arrayWithObjects:L(@"Choose the graphics..."), @"", @"Intel HD 620 (Kaby Lake)", @"hd620",
                        [NSString stringWithFormat:@"Intel HD 4600 (Haswell) - %@", L(@"in testing")], @"hd4600",
                        [NSString stringWithFormat:@"Intel HD 4000 (Ivy Bridge) - %@", L(@"not ready yet")], @"", nil];
    for (NSUInteger i = 0; i < [choices count]; i += 2) {
        [graphics addItemWithTitle:[choices objectAtIndex:i]];
        [[graphics lastItem] setRepresentedObject:[choices objectAtIndex:i + 1]];
    }
    [[graphics lastItem] setEnabled:NO];
    [graphics setTarget:self];
    [graphics setAction:@selector(changed:)];
    [[window contentView] addSubview:graphics];

    build = [self button:L(@"Build") at:NSMakeRect(20, 318, 200, 36) action:@selector(build:)];
    usb = [self button:L(@"Make USB stick...") at:NSMakeRect(226, 318, 280, 36) action:@selector(stick:)];

    status = [self label:@"" at:NSMakeRect(24, 292, 672, 18) size:12 bold:NO];
    bar = [[[NSProgressIndicator alloc] initWithFrame:NSMakeRect(24, 268, 672, 18)] autorelease];
    [bar setIndeterminate:NO];
    [bar setMaxValue:10];
    [[window contentView] addSubview:bar];

    NSScrollView *scroll = [[[NSScrollView alloc] initWithFrame:NSMakeRect(24, 20, 672, 238)] autorelease];
    [scroll setHasVerticalScroller:YES];
    [scroll setBorderType:NSBezelBorder];
    log = [[[NSTextView alloc] initWithFrame:NSMakeRect(0, 0, 656, 238)] autorelease];
    [log setEditable:NO];
    [log setFont:[NSFont userFixedPitchFontOfSize:11]];
    [log setTextColor:[NSColor textColor]];
    [log setAutoresizingMask:NSViewWidthSizable];
    [scroll setDocumentView:log];
    [[window contentView] addSubview:scroll];

    [window center];
    [window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    [self restore];

    NSArray *arguments = [[NSProcessInfo processInfo] arguments];
    NSUInteger at = [arguments indexOfObject:@"--picture"];
    if (at != NSNotFound && at + 1 < [arguments count]) {
        NSView *view = [window contentView];
        NSBitmapImageRep *drawn = [view bitmapImageRepForCachingDisplayInRect:[view bounds]];
        [view cacheDisplayInRect:[view bounds] toBitmapImageRep:drawn];
        [[drawn representationUsingType:NSBitmapImageFileTypePNG properties:[NSDictionary dictionary]]
            writeToFile:[arguments objectAtIndex:at + 1] atomically:YES];
        exit(0);
    }
}

/* what was built before: the choices are shown again, and the stick can be made when the installer is still right */
- (void)restore {
    NSData *data = [NSData dataWithContentsOfFile:[folder stringByAppendingPathComponent:@"efi/INSTALLER/golden.json"]];
    NSDictionary *made = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL] : nil;
    if (made) {
        [computer setSelectedSegment:[[made objectForKey:@"computer"] isEqual:@"PC"] ? 0 : 1];
        NSInteger i = [graphics indexOfItemWithRepresentedObject:[made objectForKey:@"graphics"]];
        if (i >= 0) [graphics selectItemAtIndex:i];
        NSTask *check = [self taskFor:@"golden_usb.py" arguments:[NSArray arrayWithObject:@"--ready"]];
        @try { [check launch]; [check waitUntilExit]; built = ![check terminationStatus]; }
        @catch (NSException *error) { built = NO; }
        if (built) drop->note = L(@"Your EFI is built. Drop it here again to build again.");
    }
    [status setStringValue:built ? L(@"The installer is ready: make the USB stick.") : L(@"Drop your EFI, choose, then Build.")];
    [self enable];
}

- (NSString *)chosenGraphics {
    NSString *value = [[graphics selectedItem] representedObject];
    return [value length] ? value : nil;
}

- (void)enable {
    BOOL idle = !task;
    [build setEnabled:idle && drop->path && [computer selectedSegment] >= 0 && [self chosenGraphics]];
    [usb setEnabled:idle && built];
    [computer setEnabled:idle];
    [graphics setEnabled:idle];
    [drop setNeedsDisplay:YES];
}

/* another EFI or another choice: what was built is not it any more */
- (void)changed:(id)sender {
    if (built) [status setStringValue:L(@"Something changed: Build again before the USB stick.")];
    built = NO;
    [bar setDoubleValue:0];
    [self enable];
}

- (void)give:(NSString *)path {
    if (task) return;
    [drop->path release];
    drop->path = [path retain];
    drop->note = nil;
    [self changed:nil];
    [status setStringValue:L(@"Choose the computer and the graphics, then Build.")];
    dispatch_async(dispatch_get_main_queue(), ^{           /* after the drag has ended */
        [[self alert:L(@"Audio, Bluetooth and Wi-Fi kexts will be turned off.")
                text:L(@"To avoid boot problems with macOS 27, Golden turns them off in its copy of your EFI. Your EFI is not changed. Set these kexts up again in Post-Install.")] runModal];
    });
}

- (NSTask *)taskFor:(NSString *)script arguments:(NSArray *)arguments {
    NSString *resources = [[NSBundle mainBundle] resourcePath];
    NSMutableDictionary *environment = [[[[NSProcessInfo processInfo] environment] mutableCopy] autorelease];
    [environment setObject:[NSString stringWithFormat:@"%@/bin:%@:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                            resources, [python stringByDeletingLastPathComponent]] forKey:@"PATH"];
    [environment setObject:[resources stringByAppendingPathComponent:@"askpass"] forKey:@"SUDO_ASKPASS"];
    [environment setObject:@"1" forKey:@"PYTHONUNBUFFERED"];
    [environment setObject:L(@"Golden needs your Mac password.") forKey:@"GOLDEN_PROMPT"];
    [environment setObject:L(@"Cancel") forKey:@"GOLDEN_CANCEL"];
    [environment setObject:@"en_US.UTF-8" forKey:@"LC_ALL"];
    NSTask *made = [[NSTask new] autorelease];
    [made setLaunchPath:python];
    NSMutableArray *all = [NSMutableArray arrayWithObjects:@"-B", [NSString stringWithFormat:@"%@/build/%@", folder, script], nil];
    [all addObjectsFromArray:arguments];
    [made setArguments:all];
    [made setEnvironment:environment];
    [made setCurrentDirectoryPath:folder];
    [made setStandardInput:[NSFileHandle fileHandleWithNullDevice]];
    return made;
}

/* \r goes back to the start of the line, as in a Terminal */
- (void)add:(NSString *)text {
    NSTextStorage *storage = [log textStorage];
    NSDictionary *look = [NSDictionary dictionaryWithObjectsAndKeys:[NSFont userFixedPitchFontOfSize:11], NSFontAttributeName,
                          [NSColor textColor], NSForegroundColorAttributeName, nil];
    NSArray *parts = [text componentsSeparatedByString:@"\r"];
    for (NSUInteger i = 0; i < [parts count]; i++) {
        if (i) {
            NSRange end = [[storage string] rangeOfString:@"\n" options:NSBackwardsSearch];
            NSUInteger start = end.location == NSNotFound ? 0 : end.location + 1;
            [storage deleteCharactersInRange:NSMakeRange(start, [storage length] - start)];
        }
        [storage appendAttributedString:[[[NSAttributedString alloc] initWithString:[parts objectAtIndex:i] attributes:look] autorelease]];
    }
    [log scrollRangeToVisible:NSMakeRange([storage length], 0)];
}

/* the progress: golden_build's "[n/10] title..." lines */
- (void)follow:(NSString *)text {
    for (NSString *line in [text componentsSeparatedByString:@"\n"]) {
        int number = 0, of = 0;
        if (sscanf([line UTF8String], "[%d/%d]", &number, &of) == 2 && of > 0) {
            [bar setMaxValue:of];
            [bar setDoubleValue:number - 1];
            [status setStringValue:line];
        }
    }
}

/* one script, its text in the window as it comes; then NEXT with its exit code */
- (void)run:(NSString *)script arguments:(NSArray *)arguments then:(void (^)(int))next {
    NSTask *made = [self taskFor:script arguments:arguments];
    NSPipe *pipe = [NSPipe pipe];
    [made setStandardOutput:pipe];
    [made setStandardError:pipe];
    task = [made retain];
    [self enable];
    @try { [made launch]; }
    @catch (NSException *error) {
        [self add:[NSString stringWithFormat:@"%@\n", [error reason]]];
        [task release];
        task = nil;
        next(127);
        return;
    }
    void (^after)(int) = [[next copy] autorelease];
    dispatch_async(dispatch_get_global_queue(0, 0), ^{
        NSFileHandle *from = [pipe fileHandleForReading];
        NSMutableData *held = [NSMutableData data];
        NSData *data;
        while ([(data = [from availableData]) length]) {
            [held appendData:data];
            NSString *text = [[[NSString alloc] initWithData:held encoding:NSUTF8StringEncoding] autorelease];
            if (!text && [held length] < 8192) continue;        /* a letter cut in two */
            [held setLength:0];
            if (text) dispatch_async(dispatch_get_main_queue(), ^{ [self add:text]; [self follow:text]; });
        }
        [made waitUntilExit];
        int code = [made terminationStatus];
        dispatch_async(dispatch_get_main_queue(), ^{
            [task release];
            task = nil;
            after(code);
            [self enable];
        });
    });
}

- (void)build:(id)sender {
    NSArray *arguments = [NSArray arrayWithObjects:drop->path, [computer selectedSegment] ? @"Laptop" : @"PC", [self chosenGraphics], nil];
    built = NO;
    [log setString:@""];
    [bar setDoubleValue:0];
    [status setStringValue:L(@"Preparing the copy of your EFI...")];
    [self run:@"golden_efi.py" arguments:arguments then:^(int code) {
        if (code) { [status setStringValue:L(@"Your EFI was not prepared: see the text below.")]; return; }
        [self run:@"golden_build.py" arguments:[NSArray array] then:^(int result) {
            built = !result;
            if (built) [bar setDoubleValue:[bar maxValue]];
            [status setStringValue:built ? L(@"Built. You can make the USB stick.") : L(@"The build stopped: see the text below.")];
            [NSApp requestUserAttention:NSInformationalRequest];
        }];
    }];
}

- (NSAlert *)alert:(NSString *)title text:(NSString *)text {
    NSAlert *alert = [[NSAlert new] autorelease];
    [alert setMessageText:title];
    [alert setInformativeText:text];
    return alert;
}

- (void)stick:(id)sender {
    NSTask *list = [self taskFor:@"golden_usb.py" arguments:[NSArray arrayWithObject:@"--sticks"]];
    NSPipe *pipe = [NSPipe pipe];
    NSArray *found = nil;
    [list setStandardOutput:pipe];
    @try {
        [list launch];
        NSData *data = [[pipe fileHandleForReading] readDataToEndOfFile];
        [list waitUntilExit];
        if (![list terminationStatus]) found = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
    } @catch (NSException *error) { found = nil; }
    if (!found) { [[self alert:L(@"The disks could not be read.") text:L(@"Try again.")] runModal]; return; }

    NSPopUpButton *menu = [[[NSPopUpButton alloc] initWithFrame:NSMakeRect(0, 0, 440, 28) pullsDown:NO] autorelease];
    [[menu menu] setAutoenablesItems:NO];
    NSInteger first = -1;
    for (NSDictionary *disk in found) {
        id why = [disk objectForKey:@"refused"];
        BOOL refused = [why isKindOfClass:[NSString class]];
        NSString *title = [NSString stringWithFormat:@"%@  -  %@  -  %.1f GB%@", [disk objectForKey:@"disk"], [disk objectForKey:@"name"],
                           [[disk objectForKey:@"size"] doubleValue] / 1e9, refused ? [NSString stringWithFormat:@"  (%@)", why] : @""];
        [menu addItemWithTitle:title];
        [[menu lastItem] setRepresentedObject:disk];
        [[menu lastItem] setEnabled:!refused];
        if (!refused && first < 0) first = [menu numberOfItems] - 1;
    }
    if (first < 0) {
        NSMutableString *all = [NSMutableString stringWithFormat:@"%@\n\n", L(@"Plug in a USB stick of 64 GB or more.")];
        for (NSMenuItem *item in [menu itemArray]) [all appendFormat:@"%@\n", [item title]];
        [[self alert:L(@"No disk can become the stick.") text:all] runModal];
        return;
    }
    [menu selectItemAtIndex:first];
    NSAlert *choose = [self alert:L(@"Which disk is the USB stick?") text:L(@"It will be erased.")];
    [choose setAccessoryView:menu];
    [choose addButtonWithTitle:L(@"Continue")];
    [choose addButtonWithTitle:L(@"Cancel")];
    if ([choose runModal] != NSAlertFirstButtonReturn) return;
    NSDictionary *disk = [[menu selectedItem] representedObject];
    NSAlert *sure = [self alert:[NSString stringWithFormat:L(@"Erase \"%@\" (%.1f GB, %@)?"), [disk objectForKey:@"name"],
                                 [[disk objectForKey:@"size"] doubleValue] / 1e9, [disk objectForKey:@"disk"]]
                           text:L(@"Everything on it will be permanently erased.")];
    [sure setAlertStyle:NSAlertStyleCritical];
    [sure addButtonWithTitle:L(@"Cancel")];          /* Return never erases */
    [sure addButtonWithTitle:L(@"Erase")];
    if ([sure runModal] != NSAlertSecondButtonReturn) return;
    [log setString:@""];
    [bar setIndeterminate:YES];
    [bar startAnimation:nil];
    [status setStringValue:L(@"Making the USB stick. Do not unplug it.")];
    [self run:@"golden_usb.py" arguments:[NSArray arrayWithObjects:@"--disk", [disk objectForKey:@"disk"], nil] then:^(int code) {
        [bar stopAnimation:nil];
        [bar setIndeterminate:NO];
        [status setStringValue:code ? L(@"The USB stick is not ready: see the text below.") : L(@"The USB stick is finished.")];
        [NSApp requestUserAttention:NSInformationalRequest];
    }];
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if (!task) return NSTerminateNow;
    NSAlert *alert = [self alert:L(@"Golden is working.") text:L(@"Quitting stops it. A USB stick being written would not be ready.")];
    [alert addButtonWithTitle:L(@"Keep Working")];
    [alert addButtonWithTitle:L(@"Quit")];
    if ([alert runModal] != NSAlertSecondButtonReturn) return NSTerminateCancel;
    [task interrupt];
    return NSTerminateNow;
}
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }
- (BOOL)windowShouldClose:(id)sender { [NSApp terminate:nil]; return NO; }
@end

int main(void) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        NSMenu *menu = [[NSMenu new] autorelease], *app = [[NSMenu new] autorelease], *edit = [[[NSMenu alloc] initWithTitle:L(@"Edit")] autorelease];
        [[menu addItemWithTitle:@"" action:NULL keyEquivalent:@""] setSubmenu:app];
        [app addItemWithTitle:L(@"Quit Golden") action:@selector(terminate:) keyEquivalent:@"q"];
        [[menu addItemWithTitle:L(@"Edit") action:NULL keyEquivalent:@""] setSubmenu:edit];
        [edit addItemWithTitle:L(@"Copy") action:@selector(copy:) keyEquivalent:@"c"];
        [edit addItemWithTitle:L(@"Select All") action:@selector(selectAll:) keyEquivalent:@"a"];
        [NSApp setMainMenu:menu];
        Golden *golden = [Golden new];
        [NSApp setDelegate:golden];
        [NSApp run];
    }
    return 0;
}
