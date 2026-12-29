/* Standalone negative control linked only to the error-propagation test. */
#include <stddef.h>
#include <errno.h>
int test_entropy_error(void *unused, size_t len) {
    (void)unused;
    (void)len;
    errno = EIO;
    return -1;
}
