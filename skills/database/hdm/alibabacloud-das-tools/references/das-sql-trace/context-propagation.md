# Runtime Context Propagation

Runtime values usually originate at an application entry point, cross concurrency boundaries in a context carrier, and are read at the SQL exit. Restore the previous context when the entry point or task completes. A missing value is preferable to attaching another request's metadata.

## Identify the Carrier

| Carrier | Examples | Boundary behavior and risks |
|---|---|---|
| Thread-local | JVM `ThreadLocal` or MDC, Python `threading.local`, Ruby `Thread.current[]`, .NET `ThreadLocal` or `[ThreadStatic]`, C/C++ `thread_local` | New threads and pool tasks do not inherit it. Reused threads can leak old values. Multiple coroutines on one thread can overwrite it |
| Inheritable thread-local | JVM `InheritableThreadLocal` | Copies once when creating a thread, not per task; unsafe as task propagation in pools |
| Async context | Python `contextvars`, Node `AsyncLocalStorage`, .NET `AsyncLocal` or `Activity.Current`, Reactor Context, Kotlin CoroutineContext, Rust task-local state and tracing spans | Usually follows async execution; verify task creation, callbacks, native extensions, and pool scheduling |
| Explicit argument | Go `context.Context` | Follows the argument only. `context.Background()`, `TODO()`, or a context-free call can break it |
| Request-isolated process | PHP-FPM, CGI | Request-scoped globals can work here, but are unsafe across requests in persistent workers or coroutines such as Swoole, RoadRunner, or Octane |
| Process-local | Elixir or Erlang process dictionary and Logger metadata | New processes do not inherit it |
| Cross-process | Queues, child processes, workers | Transfer explicitly via message or arguments only with approval. Otherwise report the gap |

## Verify Actual Boundaries

Inventory entry points and every handoff to another execution unit. Scanner output is a lead, not proof.

| Runtime | Places to inspect | Evidence to look for |
|---|---|---|
| JVM | Executors, `CompletableFuture.*Async`, `parallelStream`, async annotations, scheduler jobs, Reactor or RxJava switching, Kotlin coroutines, virtual threads | A `TaskDecorator`, TransmittableThreadLocal wrapper or agent, explicit MDC copy and restore, OpenTelemetry task wrapping, Micrometer context propagation, `asContextElement`, or `MDCContext` |
| Go | Goroutines, errgroup, worker pools, `time.AfterFunc` | The task receives the original context and DB calls use the `*Context` variants |
| Python | Threads, `ThreadPoolExecutor.submit`, `run_in_executor`, multiprocessing, gevent or eventlet, Celery | `contextvars.copy_context().run(...)`, `asyncio.to_thread`, context capture at `asyncio.create_task` creation, or explicit parameters |
| Node.js | `worker_threads`, `child_process`, `cluster`, event emitters, pool callbacks, Bull | Active `AsyncLocalStorage` scope; `AsyncResource.bind` or `AsyncLocalStorage.bind` where needed. EventEmitter listeners may see the context at emit time, not registration time |
| .NET | `new Thread`, `UnsafeQueueUserWorkItem`, `ExecutionContext.SuppressFlow`, hosted services | `AsyncLocal` or `Activity.Current` flows through supported async operations; background services need an explicit source |
| PHP | `pcntl_fork`, Swoole, ReactPHP or Amp, Laravel Octane | Coroutine or request context API, with cleanup at request end |
| Ruby | `Thread.new`, concurrent-ruby, Fiber, Sidekiq or ActiveJob | Explicit transfer; `CurrentAttributes` is scoped to the request executor |
| Rust | `tokio::spawn`, `spawn_blocking`, `std::thread::spawn`, rayon | Explicit transfer, `.instrument(span)`, and task-local initialization inside the new task |
| Elixir, Erlang, C or C++ | `Task.async`, `spawn`, GenServer calls, `std::thread`, `pthread_create`, `std::async` | Explicit arguments or reinitialized process metadata |

Classify each boundary as **propagated**, **carrier propagated but entry point uninitialized**, **not propagated**, or **unknown**. Give file and line evidence. Check every entry-point type, including HTTP, RPC, protocol tools, messages, scheduled or startup jobs, and CLI. A subprocess used only to execute SQL is an exit: construct the comment in the parent rather than transferring request state needlessly.

## Report and Resolve Gaps

For each missing, uninitialized, or unknown boundary, report its location, mechanism, and whether it loses values or mixes requests. Ask whether to extend propagation, accept missing values while preventing leaks, or omit those fields. Do not change queue protocols or executor configuration without separate approval.

1. Extend an existing mechanism first, then consider wrapping at executor construction, then individual call sites.
2. Set context before executing a task and restore the previous value in a `finally`, `defer`, or equivalent block. Do not merely clear a value that may belong to an enclosing scope. Preserve queueing, rejection policies, and order.
3. List new dependencies, context-aware method changes, or signature changes separately in the plan. If an existing carrier already leaks because the application lacks cleanup, document the issue and its impact without expanding the approved change.