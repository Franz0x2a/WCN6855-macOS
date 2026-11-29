// SPDX-License-Identifier: MIT
// Query native Watch eligibility; authenticate only with an explicit local option.
#import <Foundation/Foundation.h>
#import <LocalAuthentication/LocalAuthentication.h>
#import <SystemConfiguration/SystemConfiguration.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static NSDictionary *errorCodes(NSError *error, unsigned depth) {
    if (!error || depth == 3) return @{};
    NSMutableDictionary *result = [@{@"domain": error.domain, @"code": @(error.code)} mutableCopy];
    id underlying = error.userInfo[NSUnderlyingErrorKey];
    if ([underlying isKindOfClass:[NSError class]])
        result[@"underlying"] = errorCodes(underlying, depth + 1);
    return result;
}

static void emit(NSDictionary *fields) {
    NSISO8601DateFormatter *format = [NSISO8601DateFormatter new];
    format.formatOptions = NSISO8601DateFormatWithInternetDateTime | NSISO8601DateFormatWithFractionalSeconds;
    format.timeZone = [NSTimeZone localTimeZone];
    NSMutableDictionary *record = [fields mutableCopy];
    record[@"time"] = [format stringFromDate:[NSDate date]];
    record[@"tool"] = @"watch-preflight";
    NSData *json = [NSJSONSerialization dataWithJSONObject:record options:NSJSONWritingSortedKeys error:NULL];
    if (json) {
        fwrite(json.bytes, 1, json.length, stdout);
        fputc('\n', stdout);
        fflush(stdout);
    }
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        BOOL authenticate = argc == 2 && strcmp(argv[1], "--authenticate") == 0;
        if (argc != 1 && !authenticate) {
            BOOL help = argc == 2 && strcmp(argv[1], "--help") == 0;
            FILE *output = help ? stdout : stderr;
            fprintf(output, "Usage: watch-preflight [--authenticate]\n"
                    "Default: query native eligibility without prompting.\n"
                    "--authenticate: request a native companion-only authentication at the Mac.\n");
            return help ? 0 : 2;
        }
        uid_t consoleUID = (uid_t)-1;
        CFStringRef consoleName = SCDynamicStoreCopyConsoleUser(NULL, &consoleUID, NULL);
        if (consoleName) CFRelease(consoleName);
        BOOL consoleUser = consoleUID == getuid();
        BOOL sshSession = getenv("SSH_CONNECTION") != NULL || getenv("SSH_TTY") != NULL;
        if (authenticate && (!consoleUser || sshSession)) {
            emit(@{@"event": @"refused", @"reason": @"run-authentication-in-a-local-console-terminal"});
            return 2;
        }

        LAContext *context = [LAContext new];
        context.interactionNotAllowed = !authenticate;
        NSError *error = nil;
        BOOL eligible = [context canEvaluatePolicy:LAPolicyDeviceOwnerAuthenticationWithCompanion error:&error];
        NSMutableArray *watchMechanisms = [NSMutableArray new];
        for (LAEnvironmentMechanismCompanion *mechanism in LAEnvironment.currentUser.state.companions) {
            if (mechanism.type == LACompanionTypeWatch)
                [watchMechanisms addObject:@{@"type": @"watch", @"usable": @(mechanism.isUsable)}];
        }
        emit(@{@"event": @"preflight", @"policy": @"companion-only", @"available": @(eligible),
               @"consoleUser": @(consoleUser), @"sshSession": @(sshSession),
               @"watchMechanisms": watchMechanisms, @"error": errorCodes(error, 0)});
        if (!authenticate) {
            [context invalidate];
            return 0;
        }
        if (!eligible) {
            [context invalidate];
            return 1;
        }

        __block BOOL completed = NO;
        __block BOOL nativeSuccess = NO;
        emit(@{@"event": @"evaluation-start", @"policy": @"companion-only"});
        [context evaluatePolicy:LAPolicyDeviceOwnerAuthenticationWithCompanion
                localizedReason:@"Test Apple Watch authentication for the Bluetooth driver investigation."
                          reply:^(BOOL success, NSError *replyError) {
            dispatch_async(dispatch_get_main_queue(), ^{
                nativeSuccess = success;
                emit(@{@"event": @"native-result", @"authenticated": @(success),
                       @"error": errorCodes(replyError, 0)});
                completed = YES;
            });
        }];
        NSTimeInterval deadline = NSProcessInfo.processInfo.systemUptime + 90;
        while (!completed && NSProcessInfo.processInfo.systemUptime < deadline)
            [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.1]];
        [context invalidate];
        if (!completed) {
            emit(@{@"event": @"timeout", @"seconds": @90});
            return 1;
        }
        return nativeSuccess ? 0 : 1;
    }
}
