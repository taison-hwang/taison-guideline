#include <poll.h>
#include <pthread.h>
#include <unistd.h>

/* Python의 after_in_child는 이미 신호 상태를 초기화한 뒤에 불린다. */
static int gate = -1;
static void first_only(void) { gate = -1; }
static void before_python(void) {
    if (gate >= 0) {
        struct pollfd p = {gate, POLLIN, 0};
        write(2, "forked\n", 7);
        poll(&p, 1, 5000);
        gate = -1;
    }
}

int arm(int fd) {
    gate = fd;
    return pthread_atfork(NULL, first_only, before_python);
}
