"use strict";
var LemmaClient = (() => {
  var __create = Object.create;
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __getProtoOf = Object.getPrototypeOf;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __typeError = (msg) => {
    throw TypeError(msg);
  };
  var __defNormalProp = (obj, key, value) => key in obj ? __defProp(obj, key, { enumerable: true, configurable: true, writable: true, value }) : obj[key] = value;
  var __commonJS = (cb, mod) => function __require() {
    try {
      return mod || (0, cb[__getOwnPropNames(cb)[0]])((mod = { exports: {} }).exports, mod), mod.exports;
    } catch (e) {
      throw mod = 0, e;
    }
  };
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
    // If the importer is in node compatibility mode or this is not an ESM
    // file that has been converted to a CommonJS file using a Babel-
    // compatible transform (i.e. "__esModule" has not been set), then set
    // "default" to the CommonJS "module.exports" for node compatibility.
    isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
    mod
  ));
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
  var __publicField = (obj, key, value) => __defNormalProp(obj, typeof key !== "symbol" ? key + "" : key, value);
  var __accessCheck = (obj, member, msg) => member.has(obj) || __typeError("Cannot " + msg);
  var __privateGet = (obj, member, getter) => (__accessCheck(obj, member, "read from private field"), getter ? getter.call(obj) : member.get(obj));
  var __privateAdd = (obj, member, value) => member.has(obj) ? __typeError("Cannot add the same private member more than once") : member instanceof WeakSet ? member.add(obj) : member.set(obj, value);
  var __privateSet = (obj, member, value, setter) => (__accessCheck(obj, member, "write to private field"), setter ? setter.call(obj, value) : member.set(obj, value), value);

  // node_modules/supertokens-website/lib/build/utils/windowHandler/defaultImplementation.js
  var require_defaultImplementation = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/windowHandler/defaultImplementation.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.defaultWindowHandlerImplementation = void 0;
      function getWindowOrThrow() {
        if (typeof window === "undefined") {
          throw Error(
            "If you are using this package with server-side rendering, please make sure that you are checking if the window object is defined."
          );
        }
        return window;
      }
      var defaultLocalStorageHandler = {
        key: function(index) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().localStorage.key(index)];
            });
          });
        },
        clear: function() {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().localStorage.clear()];
            });
          });
        },
        getItem: function(key) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().localStorage.getItem(key)];
            });
          });
        },
        removeItem: function(key) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().localStorage.removeItem(key)];
            });
          });
        },
        setItem: function(key, value) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().localStorage.setItem(key, value)];
            });
          });
        },
        keySync: function(index) {
          return getWindowOrThrow().localStorage.key(index);
        },
        clearSync: function() {
          return getWindowOrThrow().localStorage.clear();
        },
        getItemSync: function(key) {
          return getWindowOrThrow().localStorage.getItem(key);
        },
        removeItemSync: function(key) {
          return getWindowOrThrow().localStorage.removeItem(key);
        },
        setItemSync: function(key, value) {
          return getWindowOrThrow().localStorage.setItem(key, value);
        }
      };
      var defaultSessionStorageHandler = {
        key: function(index) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().sessionStorage.key(index)];
            });
          });
        },
        clear: function() {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().sessionStorage.clear()];
            });
          });
        },
        getItem: function(key) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().sessionStorage.getItem(key)];
            });
          });
        },
        removeItem: function(key) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().sessionStorage.removeItem(key)];
            });
          });
        },
        setItem: function(key, value) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, getWindowOrThrow().sessionStorage.setItem(key, value)];
            });
          });
        },
        keySync: function(index) {
          return getWindowOrThrow().sessionStorage.key(index);
        },
        clearSync: function() {
          return getWindowOrThrow().sessionStorage.clear();
        },
        getItemSync: function(key) {
          return getWindowOrThrow().sessionStorage.getItem(key);
        },
        removeItemSync: function(key) {
          return getWindowOrThrow().sessionStorage.removeItem(key);
        },
        setItemSync: function(key, value) {
          return getWindowOrThrow().sessionStorage.setItem(key, value);
        }
      };
      exports.defaultWindowHandlerImplementation = {
        history: {
          replaceState: function(data, unused, url) {
            return getWindowOrThrow().history.replaceState(data, unused, url);
          },
          getState: function() {
            return getWindowOrThrow().history.state;
          }
        },
        location: {
          getHref: function() {
            return getWindowOrThrow().location.href;
          },
          setHref: function(href) {
            getWindowOrThrow().location.href = href;
          },
          getSearch: function() {
            return getWindowOrThrow().location.search;
          },
          getHash: function() {
            return getWindowOrThrow().location.hash;
          },
          getPathName: function() {
            return getWindowOrThrow().location.pathname;
          },
          assign: function(url) {
            getWindowOrThrow().location.assign(url);
          },
          getHostName: function() {
            return getWindowOrThrow().location.hostname;
          },
          getHost: function() {
            return getWindowOrThrow().location.host;
          },
          getOrigin: function() {
            return getWindowOrThrow().location.origin;
          }
        },
        getDocument: function() {
          return getWindowOrThrow().document;
        },
        getWindowUnsafe: function() {
          return getWindowOrThrow().window;
        },
        localStorage: defaultLocalStorageHandler,
        sessionStorage: defaultSessionStorageHandler
      };
    }
  });

  // node_modules/supertokens-website/lib/build/utils/windowHandler/index.js
  var require_windowHandler = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/windowHandler/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.WindowHandlerReference = void 0;
      var defaultImplementation_1 = require_defaultImplementation();
      var WindowHandlerReference = (
        /** @class */
        (function() {
          function WindowHandlerReference2(windowHandlerInput) {
            var windowHandlerFunc = function(original) {
              return original;
            };
            if (windowHandlerInput !== void 0) {
              windowHandlerFunc = windowHandlerInput;
            }
            this.windowHandler = windowHandlerFunc(defaultImplementation_1.defaultWindowHandlerImplementation);
          }
          WindowHandlerReference2.init = function(windowHandlerInput) {
            if (WindowHandlerReference2.instance !== void 0) {
              return;
            }
            WindowHandlerReference2.instance = new WindowHandlerReference2(windowHandlerInput);
          };
          WindowHandlerReference2.getReferenceOrThrow = function() {
            if (WindowHandlerReference2.instance === void 0) {
              throw new Error("SuperTokensWindowHandler must be initialized before calling this method.");
            }
            return WindowHandlerReference2.instance;
          };
          return WindowHandlerReference2;
        })()
      );
      exports.WindowHandlerReference = WindowHandlerReference;
      exports.default = WindowHandlerReference;
    }
  });

  // node_modules/supertokens-website/utils/windowHandler/index.js
  var require_windowHandler2 = __commonJS({
    "node_modules/supertokens-website/utils/windowHandler/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_windowHandler());
    }
  });

  // node_modules/supertokens-web-js/lib/build/windowHandler/index.js
  var require_windowHandler3 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/windowHandler/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.WindowHandlerReference = void 0;
      var windowHandler_1 = require_windowHandler2();
      Object.defineProperty(exports, "WindowHandlerReference", {
        enumerable: true,
        get: function() {
          return windowHandler_1.WindowHandlerReference;
        }
      });
    }
  });

  // node_modules/supertokens-web-js/lib/build/constants.js
  var require_constants = __commonJS({
    "node_modules/supertokens-web-js/lib/build/constants.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.SSR_ERROR = exports.DEFAULT_API_BASE_PATH = void 0;
      exports.DEFAULT_API_BASE_PATH = "/auth";
      exports.SSR_ERROR = "\nIf you are trying to use this method doing server-side-rendering, please make sure you move this method inside a componentDidMount method or useEffect hook.";
    }
  });

  // node_modules/supertokens-web-js/lib/build/normalisedURLDomain.js
  var require_normalisedURLDomain = __commonJS({
    "node_modules/supertokens-web-js/lib/build/normalisedURLDomain.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      var NormalisedURLDomain = (
        /** @class */
        /* @__PURE__ */ (function() {
          function NormalisedURLDomain2(url) {
            var _this = this;
            this.getAsStringDangerous = function() {
              return _this.value;
            };
            this.value = normaliseURLDomainOrThrowError(url);
          }
          return NormalisedURLDomain2;
        })()
      );
      exports.default = NormalisedURLDomain;
      function normaliseURLDomainOrThrowError(input, ignoreProtocol) {
        if (ignoreProtocol === void 0) {
          ignoreProtocol = false;
        }
        function isAnIpAddress(ipaddress) {
          return /^(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$/.test(
            ipaddress
          );
        }
        input = input.trim();
        try {
          if (!input.startsWith("http://") && !input.startsWith("https://")) {
            throw new Error("Error converting to proper URL");
          }
          var urlObj = new URL(input);
          if (ignoreProtocol) {
            if (urlObj.hostname.startsWith("localhost") || isAnIpAddress(urlObj.hostname)) {
              input = "http://" + urlObj.host;
            } else {
              input = "https://" + urlObj.host;
            }
          } else {
            input = urlObj.protocol + "//" + urlObj.host;
          }
          return input;
        } catch (err) {
        }
        if (input.startsWith("/")) {
          throw new Error("Please provide a valid domain name");
        }
        if (input.indexOf(".") === 0) {
          input = input.substr(1);
        }
        if ((input.indexOf(".") !== -1 || input.startsWith("localhost")) && !input.startsWith("http://") && !input.startsWith("https://")) {
          input = "https://" + input;
          try {
            new URL(input);
            return normaliseURLDomainOrThrowError(input, true);
          } catch (err) {
          }
        }
        throw new Error("Please provide a valid domain name");
      }
    }
  });

  // node_modules/supertokens-web-js/lib/build/normalisedURLPath.js
  var require_normalisedURLPath = __commonJS({
    "node_modules/supertokens-web-js/lib/build/normalisedURLPath.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      var NormalisedURLPath = (
        /** @class */
        /* @__PURE__ */ (function() {
          function NormalisedURLPath2(url) {
            var _this = this;
            this.startsWith = function(other) {
              return _this.value.startsWith(other.value);
            };
            this.appendPath = function(other) {
              return new NormalisedURLPath2(_this.value + other.value);
            };
            this.getAsStringDangerous = function() {
              return _this.value;
            };
            this.value = normaliseURLPathOrThrowError(url);
          }
          return NormalisedURLPath2;
        })()
      );
      exports.default = NormalisedURLPath;
      function normaliseURLPathOrThrowError(input) {
        input = input.trim();
        try {
          if (!input.startsWith("http://") && !input.startsWith("https://")) {
            throw new Error("Error converting to proper URL");
          }
          var urlObj = new URL(input);
          input = urlObj.pathname;
          if (input.charAt(input.length - 1) === "/") {
            return input.substr(0, input.length - 1);
          }
          return input;
        } catch (err) {
        }
        if ((domainGiven(input) || input.startsWith("localhost")) && !input.startsWith("http://") && !input.startsWith("https://")) {
          input = "http://" + input;
          return normaliseURLPathOrThrowError(input);
        }
        if (input.charAt(0) !== "/") {
          input = "/" + input;
        }
        try {
          new URL("http://example.com" + input);
          return normaliseURLPathOrThrowError("http://example.com" + input);
        } catch (err) {
          throw new Error("Please provide a valid URL path");
        }
      }
      function domainGiven(input) {
        if (input.indexOf(".") === -1 || input.startsWith("/")) {
          return false;
        }
        try {
          var url = new URL(input);
          return url.hostname.indexOf(".") !== -1;
        } catch (e) {
        }
        try {
          var url = new URL("http://" + input);
          return url.hostname.indexOf(".") !== -1;
        } catch (e) {
        }
        return false;
      }
    }
  });

  // node_modules/supertokens-web-js/lib/build/types.js
  var require_types = __commonJS({
    "node_modules/supertokens-web-js/lib/build/types.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.nonPublicConfigProperties = void 0;
      exports.nonPublicConfigProperties = ["experimental"];
    }
  });

  // node_modules/supertokens-website/lib/build/normalisedURLDomain.js
  var require_normalisedURLDomain2 = __commonJS({
    "node_modules/supertokens-website/lib/build/normalisedURLDomain.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.isAnIpAddress = void 0;
      function isAnIpAddress(ipaddress) {
        return /^(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$/.test(
          ipaddress
        );
      }
      exports.isAnIpAddress = isAnIpAddress;
      var NormalisedURLDomain = (
        /** @class */
        /* @__PURE__ */ (function() {
          function NormalisedURLDomain2(url) {
            var _this = this;
            this.getAsStringDangerous = function() {
              return _this.value;
            };
            this.value = normaliseURLDomainOrThrowError(url);
          }
          return NormalisedURLDomain2;
        })()
      );
      exports.default = NormalisedURLDomain;
      function normaliseURLDomainOrThrowError(input, ignoreProtocol) {
        if (ignoreProtocol === void 0) {
          ignoreProtocol = false;
        }
        input = input.trim();
        try {
          if (!input.startsWith("http://") && !input.startsWith("https://")) {
            throw new Error("converting to proper URL");
          }
          var urlObj = new URL(input);
          if (ignoreProtocol) {
            if (urlObj.hostname.startsWith("localhost") || isAnIpAddress(urlObj.hostname)) {
              input = "http://" + urlObj.host;
            } else {
              input = "https://" + urlObj.host;
            }
          } else {
            input = urlObj.protocol + "//" + urlObj.host;
          }
          return input;
        } catch (err) {
        }
        if (input.startsWith("/")) {
          throw new Error("Please provide a valid domain name");
        }
        if (input.indexOf(".") === 0) {
          input = input.substr(1);
        }
        if ((input.indexOf(".") !== -1 || input.startsWith("localhost")) && !input.startsWith("http://") && !input.startsWith("https://")) {
          input = "https://" + input;
          try {
            new URL(input);
            return normaliseURLDomainOrThrowError(input, true);
          } catch (err) {
          }
        }
        throw new Error("Please provide a valid domain name");
      }
    }
  });

  // node_modules/supertokens-website/lib/build/normalisedURLPath.js
  var require_normalisedURLPath2 = __commonJS({
    "node_modules/supertokens-website/lib/build/normalisedURLPath.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      var NormalisedURLPath = (
        /** @class */
        /* @__PURE__ */ (function() {
          function NormalisedURLPath2(url) {
            var _this = this;
            this.startsWith = function(other) {
              return _this.value.startsWith(other.value);
            };
            this.appendPath = function(other) {
              return new NormalisedURLPath2(_this.value + other.value);
            };
            this.getAsStringDangerous = function() {
              return _this.value;
            };
            this.value = normaliseURLPathOrThrowError(url);
          }
          return NormalisedURLPath2;
        })()
      );
      exports.default = NormalisedURLPath;
      function normaliseURLPathOrThrowError(input) {
        input = input.trim();
        try {
          if (!input.startsWith("http://") && !input.startsWith("https://")) {
            throw new Error("converting to proper URL");
          }
          var urlObj = new URL(input);
          input = urlObj.pathname;
          if (input.charAt(input.length - 1) === "/") {
            return input.substr(0, input.length - 1);
          }
          return input;
        } catch (err) {
        }
        if ((domainGiven(input) || input.startsWith("localhost")) && !input.startsWith("http://") && !input.startsWith("https://")) {
          input = "http://" + input;
          return normaliseURLPathOrThrowError(input);
        }
        if (input.charAt(0) !== "/") {
          input = "/" + input;
        }
        try {
          new URL("http://example.com" + input);
          return normaliseURLPathOrThrowError("http://example.com" + input);
        } catch (err) {
          throw new Error("Please provide a valid URL path");
        }
      }
      function domainGiven(input) {
        if (input.indexOf(".") === -1 || input.startsWith("/")) {
          return false;
        }
        try {
          var url = new URL(input);
          return url.hostname.indexOf(".") !== -1;
        } catch (e) {
        }
        try {
          var url = new URL("http://" + input);
          return url.hostname.indexOf(".") !== -1;
        } catch (e) {
        }
        return false;
      }
    }
  });

  // node_modules/supertokens-website/lib/build/utils/index.js
  var require_utils = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/index.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.matchesDomainOrSubdomain = exports.getNormalisedUserContext = exports.validateAndNormaliseInputOrThrowError = exports.normaliseSessionScopeOrThrowError = exports.normaliseURLPathOrThrowError = exports.normaliseURLDomainOrThrowError = void 0;
      var normalisedURLDomain_1 = require_normalisedURLDomain2();
      var normalisedURLPath_1 = require_normalisedURLPath2();
      var windowHandler_1 = require_windowHandler();
      function normaliseURLDomainOrThrowError(input) {
        var str = new normalisedURLDomain_1.default(input).getAsStringDangerous();
        return str;
      }
      exports.normaliseURLDomainOrThrowError = normaliseURLDomainOrThrowError;
      function normaliseURLPathOrThrowError(input) {
        return new normalisedURLPath_1.default(input).getAsStringDangerous();
      }
      exports.normaliseURLPathOrThrowError = normaliseURLPathOrThrowError;
      function normaliseSessionScopeOrThrowError(sessionScope) {
        function helper(sessionScope2) {
          sessionScope2 = sessionScope2.trim().toLowerCase();
          if (sessionScope2.startsWith(".")) {
            sessionScope2 = sessionScope2.substr(1);
          }
          if (!sessionScope2.startsWith("http://") && !sessionScope2.startsWith("https://")) {
            sessionScope2 = "http://" + sessionScope2;
          }
          try {
            var urlObj = new URL(sessionScope2);
            sessionScope2 = urlObj.hostname;
            return sessionScope2;
          } catch (err) {
            throw new Error("Please provide a valid sessionScope");
          }
        }
        var noDotNormalised = helper(sessionScope);
        if (noDotNormalised === "localhost" || (0, normalisedURLDomain_1.isAnIpAddress)(noDotNormalised)) {
          return noDotNormalised;
        }
        if (sessionScope.startsWith(".")) {
          return "." + noDotNormalised;
        }
        return noDotNormalised;
      }
      exports.normaliseSessionScopeOrThrowError = normaliseSessionScopeOrThrowError;
      function validateAndNormaliseInputOrThrowError(options) {
        var _this = this;
        var apiDomain = normaliseURLDomainOrThrowError(options.apiDomain);
        var apiBasePath = normaliseURLPathOrThrowError("/auth");
        if (options.apiBasePath !== void 0) {
          apiBasePath = normaliseURLPathOrThrowError(options.apiBasePath);
        }
        var defaultSessionScope = windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getHostName();
        var sessionTokenFrontendDomain = normaliseSessionScopeOrThrowError(
          options !== void 0 && options.sessionTokenFrontendDomain !== void 0 ? options.sessionTokenFrontendDomain : defaultSessionScope
        );
        var sessionExpiredStatusCode = 401;
        if (options.sessionExpiredStatusCode !== void 0) {
          sessionExpiredStatusCode = options.sessionExpiredStatusCode;
        }
        var invalidClaimStatusCode = 403;
        if (options.invalidClaimStatusCode !== void 0) {
          invalidClaimStatusCode = options.invalidClaimStatusCode;
        }
        if (sessionExpiredStatusCode === invalidClaimStatusCode) {
          throw new Error("sessionExpiredStatusCode and invalidClaimStatusCode cannot be the same.");
        }
        var autoAddCredentials = true;
        if (options.autoAddCredentials !== void 0) {
          autoAddCredentials = options.autoAddCredentials;
        }
        var isInIframe = false;
        if (options.isInIframe !== void 0) {
          isInIframe = options.isInIframe;
        }
        var sessionTokenBackendDomain = void 0;
        if (options.sessionTokenBackendDomain !== void 0) {
          sessionTokenBackendDomain = normaliseSessionScopeOrThrowError(options.sessionTokenBackendDomain);
        }
        var maxRetryAttemptsForSessionRefresh = 10;
        if (options.maxRetryAttemptsForSessionRefresh !== void 0) {
          if (options.maxRetryAttemptsForSessionRefresh < 0) {
            throw new Error("maxRetryAttemptsForSessionRefresh must be greater than or equal to 0.");
          }
          maxRetryAttemptsForSessionRefresh = options.maxRetryAttemptsForSessionRefresh;
        }
        var preAPIHook = function(context) {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, { url: context.url, requestInit: context.requestInit }];
            });
          });
        };
        if (options.preAPIHook !== void 0) {
          preAPIHook = options.preAPIHook;
        }
        var postAPIHook = function() {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [
                2
                /*return*/
              ];
            });
          });
        };
        if (options.postAPIHook !== void 0) {
          postAPIHook = options.postAPIHook;
        }
        var onHandleEvent = function() {
        };
        if (options.onHandleEvent !== void 0) {
          onHandleEvent = options.onHandleEvent;
        }
        var override = __assign(
          {
            functions: function(oI) {
              return oI;
            }
          },
          options.override
        );
        return {
          apiDomain,
          apiBasePath,
          sessionTokenFrontendDomain,
          sessionExpiredStatusCode,
          invalidClaimStatusCode,
          autoAddCredentials,
          isInIframe,
          tokenTransferMethod: options.tokenTransferMethod !== void 0 ? options.tokenTransferMethod : "cookie",
          sessionTokenBackendDomain,
          maxRetryAttemptsForSessionRefresh,
          preAPIHook,
          postAPIHook,
          onHandleEvent,
          override
        };
      }
      exports.validateAndNormaliseInputOrThrowError = validateAndNormaliseInputOrThrowError;
      function getNormalisedUserContext(userContext) {
        if (userContext === void 0) {
          return {};
        }
        return userContext;
      }
      exports.getNormalisedUserContext = getNormalisedUserContext;
      function matchesDomainOrSubdomain(hostname, str) {
        var parts = hostname.split(".");
        for (var i = 0; i < parts.length; i++) {
          var subdomainCandidate = parts.slice(i).join(".");
          if (subdomainCandidate === str || ".".concat(subdomainCandidate) === str) {
            return true;
          }
        }
        return false;
      }
      exports.matchesDomainOrSubdomain = matchesDomainOrSubdomain;
    }
  });

  // node_modules/supertokens-website/lib/build/processState.js
  var require_processState = __commonJS({
    "node_modules/supertokens-website/lib/build/processState.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.ProcessState = exports.PROCESS_STATE = void 0;
      var PROCESS_STATE;
      (function(PROCESS_STATE2) {
        PROCESS_STATE2[PROCESS_STATE2["CALLING_INTERCEPTION_REQUEST"] = 0] = "CALLING_INTERCEPTION_REQUEST";
        PROCESS_STATE2[PROCESS_STATE2["CALLING_INTERCEPTION_RESPONSE"] = 1] = "CALLING_INTERCEPTION_RESPONSE";
      })(PROCESS_STATE = exports.PROCESS_STATE || (exports.PROCESS_STATE = {}));
      var ProcessState = (
        /** @class */
        (function() {
          function ProcessState2() {
            var _this = this;
            this.history = [];
            this.addState = function(state) {
              try {
                if (process !== void 0 && process.env !== void 0 && process.env.TEST_MODE === "testing") {
                  _this.history.push(state);
                }
              } catch (ignored) {
              }
            };
            this.getEventByLastEventByName = function(state) {
              for (var i = _this.history.length - 1; i >= 0; i--) {
                if (_this.history[i] == state) {
                  return _this.history[i];
                }
              }
              return void 0;
            };
            this.reset = function() {
              _this.history = [];
            };
            this.waitForEvent = function(state, timeInMS) {
              if (timeInMS === void 0) {
                timeInMS = 7e3;
              }
              return __awaiter(_this, void 0, void 0, function() {
                var startTime;
                var _this2 = this;
                return __generator(this, function(_a2) {
                  startTime = Date.now();
                  return [
                    2,
                    new Promise(function(resolve2) {
                      var actualThis = _this2;
                      function tryAndGet() {
                        var result = actualThis.getEventByLastEventByName(state);
                        if (result === void 0) {
                          if (Date.now() - startTime > timeInMS) {
                            resolve2(void 0);
                          } else {
                            setTimeout(tryAndGet, 1e3);
                          }
                        } else {
                          resolve2(result);
                        }
                      }
                      tryAndGet();
                    })
                  ];
                });
              });
            };
          }
          ProcessState2.getInstance = function() {
            if (ProcessState2.instance == void 0) {
              ProcessState2.instance = new ProcessState2();
            }
            return ProcessState2.instance;
          };
          return ProcessState2;
        })()
      );
      exports.ProcessState = ProcessState;
    }
  });

  // node_modules/supertokens-website/lib/build/version.js
  var require_version = __commonJS({
    "node_modules/supertokens-website/lib/build/version.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.supported_fdi = exports.package_version = void 0;
      exports.package_version = "20.1.6";
      exports.supported_fdi = ["1.16", "1.17", "1.18", "1.19", "2.0", "3.0", "3.1", "4.0", "4.1"];
    }
  });

  // node_modules/supertokens-website/lib/build/utils/cookieHandler/defaultImplementation.js
  var require_defaultImplementation2 = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/cookieHandler/defaultImplementation.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.defaultCookieHandlerImplementation = void 0;
      var windowHandler_1 = require_windowHandler();
      exports.defaultCookieHandlerImplementation = {
        getCookie: function() {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [
                2,
                windowHandler_1.default.getReferenceOrThrow().windowHandler.getWindowUnsafe().document.cookie
              ];
            });
          });
        },
        setCookie: function(cookieString) {
          return __awaiter(this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              windowHandler_1.default.getReferenceOrThrow().windowHandler.getWindowUnsafe().document.cookie = cookieString;
              return [
                2
                /*return*/
              ];
            });
          });
        }
      };
    }
  });

  // node_modules/supertokens-website/lib/build/utils/cookieHandler/index.js
  var require_cookieHandler = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/cookieHandler/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.CookieHandlerReference = void 0;
      var defaultImplementation_1 = require_defaultImplementation2();
      var CookieHandlerReference = (
        /** @class */
        (function() {
          function CookieHandlerReference2(cookieHandlerInput) {
            var cookieHandlerFunc = function(original) {
              return original;
            };
            if (cookieHandlerInput !== void 0) {
              cookieHandlerFunc = cookieHandlerInput;
            }
            this.cookieHandler = cookieHandlerFunc(defaultImplementation_1.defaultCookieHandlerImplementation);
          }
          CookieHandlerReference2.init = function(cookieHandlerInput) {
            if (CookieHandlerReference2.instance !== void 0) {
              return;
            }
            CookieHandlerReference2.instance = new CookieHandlerReference2(cookieHandlerInput);
          };
          CookieHandlerReference2.getReferenceOrThrow = function() {
            if (CookieHandlerReference2.instance === void 0) {
              throw new Error("SuperTokensCookieHandler must be initialized before calling this method.");
            }
            return CookieHandlerReference2.instance;
          };
          return CookieHandlerReference2;
        })()
      );
      exports.CookieHandlerReference = CookieHandlerReference;
      exports.default = CookieHandlerReference;
    }
  });

  // node_modules/browser-tabs-lock/processLock.js
  var require_processLock = __commonJS({
    "node_modules/browser-tabs-lock/processLock.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      var ProcessLocking = (
        /** @class */
        (function() {
          function ProcessLocking2() {
            var _this = this;
            this.locked = /* @__PURE__ */ new Map();
            this.addToLocked = function(key, toAdd) {
              var callbacks = _this.locked.get(key);
              if (callbacks === void 0) {
                if (toAdd === void 0) {
                  _this.locked.set(key, []);
                } else {
                  _this.locked.set(key, [toAdd]);
                }
              } else {
                if (toAdd !== void 0) {
                  callbacks.unshift(toAdd);
                  _this.locked.set(key, callbacks);
                }
              }
            };
            this.isLocked = function(key) {
              return _this.locked.has(key);
            };
            this.lock = function(key) {
              return new Promise(function(resolve2, reject) {
                if (_this.isLocked(key)) {
                  _this.addToLocked(key, resolve2);
                } else {
                  _this.addToLocked(key);
                  resolve2();
                }
              });
            };
            this.unlock = function(key) {
              var callbacks = _this.locked.get(key);
              if (callbacks === void 0 || callbacks.length === 0) {
                _this.locked.delete(key);
                return;
              }
              var toCall = callbacks.pop();
              _this.locked.set(key, callbacks);
              if (toCall !== void 0) {
                setTimeout(toCall, 0);
              }
            };
          }
          ProcessLocking2.getInstance = function() {
            if (ProcessLocking2.instance === void 0) {
              ProcessLocking2.instance = new ProcessLocking2();
            }
            return ProcessLocking2.instance;
          };
          return ProcessLocking2;
        })()
      );
      function getLock() {
        return ProcessLocking.getInstance();
      }
      exports.default = getLock;
    }
  });

  // node_modules/browser-tabs-lock/index.js
  var require_browser_tabs_lock = __commonJS({
    "node_modules/browser-tabs-lock/index.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : new P(function(resolve3) {
              resolve3(result.value);
            }).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = { label: 0, sent: function() {
          if (t[0] & 1) throw t[1];
          return t[1];
        }, trys: [], ops: [] }, f, y, t, g;
        return g = { next: verb(0), "throw": verb(1), "return": verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_) try {
            if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done) return t;
            if (y = 0, t) op = [op[0] & 2, t.value];
            switch (op[0]) {
              case 0:
              case 1:
                t = op;
                break;
              case 4:
                _.label++;
                return { value: op[1], done: false };
              case 5:
                _.label++;
                y = op[1];
                op = [0];
                continue;
              case 7:
                op = _.ops.pop();
                _.trys.pop();
                continue;
              default:
                if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                  _ = 0;
                  continue;
                }
                if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                  _.label = op[1];
                  break;
                }
                if (op[0] === 6 && _.label < t[1]) {
                  _.label = t[1];
                  t = op;
                  break;
                }
                if (t && _.label < t[2]) {
                  _.label = t[2];
                  _.ops.push(op);
                  break;
                }
                if (t[2]) _.ops.pop();
                _.trys.pop();
                continue;
            }
            op = body.call(thisArg, _);
          } catch (e) {
            op = [6, e];
            y = 0;
          } finally {
            f = t = 0;
          }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      var _this = exports;
      Object.defineProperty(exports, "__esModule", { value: true });
      var processLock_1 = require_processLock();
      var LOCK_STORAGE_KEY = "browser-tabs-lock-key";
      var DEFAULT_STORAGE_HANDLER = {
        key: function(index) {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              throw new Error("Unsupported");
            });
          });
        },
        getItem: function(key) {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              throw new Error("Unsupported");
            });
          });
        },
        clear: function() {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              return [2, window.localStorage.clear()];
            });
          });
        },
        removeItem: function(key) {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              throw new Error("Unsupported");
            });
          });
        },
        setItem: function(key, value) {
          return __awaiter(_this, void 0, void 0, function() {
            return __generator(this, function(_a2) {
              throw new Error("Unsupported");
            });
          });
        },
        keySync: function(index) {
          return window.localStorage.key(index);
        },
        getItemSync: function(key) {
          return window.localStorage.getItem(key);
        },
        clearSync: function() {
          return window.localStorage.clear();
        },
        removeItemSync: function(key) {
          return window.localStorage.removeItem(key);
        },
        setItemSync: function(key, value) {
          return window.localStorage.setItem(key, value);
        }
      };
      function delay(milliseconds) {
        return new Promise(function(resolve2) {
          return setTimeout(resolve2, milliseconds);
        });
      }
      function generateRandomString(length) {
        var CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz";
        var randomstring = "";
        for (var i = 0; i < length; i++) {
          var INDEX = Math.floor(Math.random() * CHARS.length);
          randomstring += CHARS[INDEX];
        }
        return randomstring;
      }
      function getLockId() {
        return Date.now().toString() + generateRandomString(15);
      }
      var SuperTokensLock = (
        /** @class */
        (function() {
          function SuperTokensLock2(storageHandler) {
            this.acquiredIatSet = /* @__PURE__ */ new Set();
            this.storageHandler = void 0;
            this.id = getLockId();
            this.acquireLock = this.acquireLock.bind(this);
            this.releaseLock = this.releaseLock.bind(this);
            this.releaseLock__private__ = this.releaseLock__private__.bind(this);
            this.waitForSomethingToChange = this.waitForSomethingToChange.bind(this);
            this.refreshLockWhileAcquired = this.refreshLockWhileAcquired.bind(this);
            this.storageHandler = storageHandler;
            if (SuperTokensLock2.waiters === void 0) {
              SuperTokensLock2.waiters = [];
            }
          }
          SuperTokensLock2.prototype.acquireLock = function(lockKey, timeout) {
            if (timeout === void 0) {
              timeout = 5e3;
            }
            return __awaiter(this, void 0, void 0, function() {
              var iat, MAX_TIME, STORAGE_KEY2, STORAGE, lockObj, TIMEOUT_KEY, lockObjPostDelay, parsedLockObjPostDelay;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    iat = Date.now() + generateRandomString(4);
                    MAX_TIME = Date.now() + timeout;
                    STORAGE_KEY2 = LOCK_STORAGE_KEY + "-" + lockKey;
                    STORAGE = this.storageHandler === void 0 ? DEFAULT_STORAGE_HANDLER : this.storageHandler;
                    _a2.label = 1;
                  case 1:
                    if (!(Date.now() < MAX_TIME)) return [3, 8];
                    return [4, delay(30)];
                  case 2:
                    _a2.sent();
                    lockObj = STORAGE.getItemSync(STORAGE_KEY2);
                    if (!(lockObj === null)) return [3, 5];
                    TIMEOUT_KEY = this.id + "-" + lockKey + "-" + iat;
                    return [4, delay(Math.floor(Math.random() * 25))];
                  case 3:
                    _a2.sent();
                    STORAGE.setItemSync(STORAGE_KEY2, JSON.stringify({
                      id: this.id,
                      iat,
                      timeoutKey: TIMEOUT_KEY,
                      timeAcquired: Date.now(),
                      timeRefreshed: Date.now()
                    }));
                    return [4, delay(30)];
                  case 4:
                    _a2.sent();
                    lockObjPostDelay = STORAGE.getItemSync(STORAGE_KEY2);
                    if (lockObjPostDelay !== null) {
                      parsedLockObjPostDelay = JSON.parse(lockObjPostDelay);
                      if (parsedLockObjPostDelay.id === this.id && parsedLockObjPostDelay.iat === iat) {
                        this.acquiredIatSet.add(iat);
                        this.refreshLockWhileAcquired(STORAGE_KEY2, iat);
                        return [2, true];
                      }
                    }
                    return [3, 7];
                  case 5:
                    SuperTokensLock2.lockCorrector(this.storageHandler === void 0 ? DEFAULT_STORAGE_HANDLER : this.storageHandler);
                    return [4, this.waitForSomethingToChange(MAX_TIME)];
                  case 6:
                    _a2.sent();
                    _a2.label = 7;
                  case 7:
                    iat = Date.now() + generateRandomString(4);
                    return [3, 1];
                  case 8:
                    return [2, false];
                }
              });
            });
          };
          SuperTokensLock2.prototype.refreshLockWhileAcquired = function(storageKey, iat) {
            return __awaiter(this, void 0, void 0, function() {
              var _this2 = this;
              return __generator(this, function(_a2) {
                setTimeout(function() {
                  return __awaiter(_this2, void 0, void 0, function() {
                    var STORAGE, lockObj, parsedLockObj;
                    return __generator(this, function(_a3) {
                      switch (_a3.label) {
                        case 0:
                          return [4, processLock_1.default().lock(iat)];
                        case 1:
                          _a3.sent();
                          if (!this.acquiredIatSet.has(iat)) {
                            processLock_1.default().unlock(iat);
                            return [
                              2
                              /*return*/
                            ];
                          }
                          STORAGE = this.storageHandler === void 0 ? DEFAULT_STORAGE_HANDLER : this.storageHandler;
                          lockObj = STORAGE.getItemSync(storageKey);
                          if (lockObj !== null) {
                            parsedLockObj = JSON.parse(lockObj);
                            parsedLockObj.timeRefreshed = Date.now();
                            STORAGE.setItemSync(storageKey, JSON.stringify(parsedLockObj));
                            processLock_1.default().unlock(iat);
                          } else {
                            processLock_1.default().unlock(iat);
                            return [
                              2
                              /*return*/
                            ];
                          }
                          this.refreshLockWhileAcquired(storageKey, iat);
                          return [
                            2
                            /*return*/
                          ];
                      }
                    });
                  });
                }, 1e3);
                return [
                  2
                  /*return*/
                ];
              });
            });
          };
          SuperTokensLock2.prototype.waitForSomethingToChange = function(MAX_TIME) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    return [4, new Promise(function(resolve2) {
                      var resolvedCalled = false;
                      var startedAt = Date.now();
                      var MIN_TIME_TO_WAIT = 50;
                      var removedListeners = false;
                      function stopWaiting() {
                        if (!removedListeners) {
                          window.removeEventListener("storage", stopWaiting);
                          SuperTokensLock2.removeFromWaiting(stopWaiting);
                          clearTimeout(timeOutId);
                          removedListeners = true;
                        }
                        if (!resolvedCalled) {
                          resolvedCalled = true;
                          var timeToWait = MIN_TIME_TO_WAIT - (Date.now() - startedAt);
                          if (timeToWait > 0) {
                            setTimeout(resolve2, timeToWait);
                          } else {
                            resolve2(null);
                          }
                        }
                      }
                      window.addEventListener("storage", stopWaiting);
                      SuperTokensLock2.addToWaiting(stopWaiting);
                      var timeOutId = setTimeout(stopWaiting, Math.max(0, MAX_TIME - Date.now()));
                    })];
                  case 1:
                    _a2.sent();
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          };
          SuperTokensLock2.addToWaiting = function(func) {
            this.removeFromWaiting(func);
            if (SuperTokensLock2.waiters === void 0) {
              return;
            }
            SuperTokensLock2.waiters.push(func);
          };
          SuperTokensLock2.removeFromWaiting = function(func) {
            if (SuperTokensLock2.waiters === void 0) {
              return;
            }
            SuperTokensLock2.waiters = SuperTokensLock2.waiters.filter(function(i) {
              return i !== func;
            });
          };
          SuperTokensLock2.notifyWaiters = function() {
            if (SuperTokensLock2.waiters === void 0) {
              return;
            }
            var waiters = SuperTokensLock2.waiters.slice();
            waiters.forEach(function(i) {
              return i();
            });
          };
          SuperTokensLock2.prototype.releaseLock = function(lockKey) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    return [4, this.releaseLock__private__(lockKey)];
                  case 1:
                    return [2, _a2.sent()];
                }
              });
            });
          };
          SuperTokensLock2.prototype.releaseLock__private__ = function(lockKey) {
            return __awaiter(this, void 0, void 0, function() {
              var STORAGE, STORAGE_KEY2, lockObj, parsedlockObj;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    STORAGE = this.storageHandler === void 0 ? DEFAULT_STORAGE_HANDLER : this.storageHandler;
                    STORAGE_KEY2 = LOCK_STORAGE_KEY + "-" + lockKey;
                    lockObj = STORAGE.getItemSync(STORAGE_KEY2);
                    if (lockObj === null) {
                      return [
                        2
                        /*return*/
                      ];
                    }
                    parsedlockObj = JSON.parse(lockObj);
                    if (!(parsedlockObj.id === this.id)) return [3, 2];
                    return [4, processLock_1.default().lock(parsedlockObj.iat)];
                  case 1:
                    _a2.sent();
                    this.acquiredIatSet.delete(parsedlockObj.iat);
                    STORAGE.removeItemSync(STORAGE_KEY2);
                    processLock_1.default().unlock(parsedlockObj.iat);
                    SuperTokensLock2.notifyWaiters();
                    _a2.label = 2;
                  case 2:
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          };
          SuperTokensLock2.lockCorrector = function(storageHandler) {
            var MIN_ALLOWED_TIME = Date.now() - 5e3;
            var STORAGE = storageHandler;
            var KEYS = [];
            var currIndex = 0;
            while (true) {
              var key = STORAGE.keySync(currIndex);
              if (key === null) {
                break;
              }
              KEYS.push(key);
              currIndex++;
            }
            var notifyWaiters = false;
            for (var i = 0; i < KEYS.length; i++) {
              var LOCK_KEY = KEYS[i];
              if (LOCK_KEY.includes(LOCK_STORAGE_KEY)) {
                var lockObj = STORAGE.getItemSync(LOCK_KEY);
                if (lockObj !== null) {
                  var parsedlockObj = JSON.parse(lockObj);
                  if (parsedlockObj.timeRefreshed === void 0 && parsedlockObj.timeAcquired < MIN_ALLOWED_TIME || parsedlockObj.timeRefreshed !== void 0 && parsedlockObj.timeRefreshed < MIN_ALLOWED_TIME) {
                    STORAGE.removeItemSync(LOCK_KEY);
                    notifyWaiters = true;
                  }
                }
              }
            }
            if (notifyWaiters) {
              SuperTokensLock2.notifyWaiters();
            }
          };
          SuperTokensLock2.waiters = void 0;
          return SuperTokensLock2;
        })()
      );
      exports.default = SuperTokensLock;
    }
  });

  // node_modules/supertokens-website/lib/build/utils/lockFactory/index.js
  var require_lockFactory = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/lockFactory/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.LockFactoryReference = void 0;
      var browser_tabs_lock_1 = require_browser_tabs_lock();
      var defaultFactory = function(storageHandler) {
        return function() {
          return Promise.resolve(new browser_tabs_lock_1.default(storageHandler));
        };
      };
      var LockFactoryReference = (
        /** @class */
        (function() {
          function LockFactoryReference2(lockFactory) {
            this.lockFactory = lockFactory;
          }
          LockFactoryReference2.init = function(lockFactory, storageHandler) {
            if (this.instance !== void 0) {
              return;
            }
            this.instance = new LockFactoryReference2(
              lockFactory !== null && lockFactory !== void 0 ? lockFactory : defaultFactory(storageHandler)
            );
          };
          LockFactoryReference2.getReferenceOrThrow = function() {
            if (LockFactoryReference2.instance === void 0) {
              throw new Error("SuperTokensLockReference must be initialized before calling this method.");
            }
            return LockFactoryReference2.instance;
          };
          return LockFactoryReference2;
        })()
      );
      exports.LockFactoryReference = LockFactoryReference;
      exports.default = LockFactoryReference;
    }
  });

  // node_modules/supertokens-website/lib/build/logger.js
  var require_logger = __commonJS({
    "node_modules/supertokens-website/lib/build/logger.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.logDebugMessage = exports.disableLogging = exports.enableLogging = void 0;
      var version_1 = require_version();
      var SUPERTOKENS_DEBUG_NAMESPACE = "com.supertokens";
      var __supertokensWebsiteLogging = false;
      function enableLogging() {
        __supertokensWebsiteLogging = true;
      }
      exports.enableLogging = enableLogging;
      function disableLogging() {
        __supertokensWebsiteLogging = false;
      }
      exports.disableLogging = disableLogging;
      function logDebugMessage(message) {
        if (__supertokensWebsiteLogging) {
          console.log(
            "".concat(SUPERTOKENS_DEBUG_NAMESPACE, ' {t: "').concat((/* @__PURE__ */ new Date()).toISOString(), '", message: "').concat(message, '", supertokens-website-ver: "').concat(version_1.package_version, '"}')
          );
        }
      }
      exports.logDebugMessage = logDebugMessage;
    }
  });

  // node_modules/supertokens-website/lib/build/utils/dateProvider/defaultImplementation.js
  var require_defaultImplementation3 = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/dateProvider/defaultImplementation.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.DateProvider = void 0;
      var windowHandler_1 = require_windowHandler();
      var DateProvider = (
        /** @class */
        (function() {
          function DateProvider2() {
            this.clockSkewInMillis = 0;
            this.thresholdInSeconds = 7;
          }
          DateProvider2.init = function() {
            if (DateProvider2.instance !== void 0) {
              return;
            }
            DateProvider2.instance = new DateProvider2();
            var localStorage2 = windowHandler_1.default.getReferenceOrThrow().windowHandler.localStorage;
            var stored = localStorage2.getItemSync(DateProvider2.CLOCK_SKEW_KEY);
            var clockSkewInMillis = stored !== null ? parseInt(stored, 10) : 0;
            DateProvider2.instance.setClientClockSkewInMillis(clockSkewInMillis);
          };
          DateProvider2.getReferenceOrThrow = function() {
            if (DateProvider2.instance === void 0) {
              throw new Error("DateProvider must be initialized before calling this method.");
            }
            return DateProvider2.instance;
          };
          DateProvider2.prototype.getThresholdInSeconds = function() {
            return this.thresholdInSeconds;
          };
          DateProvider2.prototype.setThresholdInSeconds = function(thresholdInSeconds) {
            this.thresholdInSeconds = thresholdInSeconds;
          };
          DateProvider2.prototype.setClientClockSkewInMillis = function(clockSkewInMillis) {
            this.clockSkewInMillis = Math.abs(clockSkewInMillis) >= this.thresholdInSeconds * 1e3 ? clockSkewInMillis : 0;
            var localStorage2 = windowHandler_1.default.getReferenceOrThrow().windowHandler.localStorage;
            localStorage2.setItemSync(DateProvider2.CLOCK_SKEW_KEY, String(clockSkewInMillis));
          };
          DateProvider2.prototype.getClientClockSkewInMillis = function() {
            return this.clockSkewInMillis;
          };
          DateProvider2.prototype.now = function() {
            return Date.now() + this.getClientClockSkewInMillis();
          };
          DateProvider2.CLOCK_SKEW_KEY = "__st_clockSkewInMillis";
          return DateProvider2;
        })()
      );
      exports.DateProvider = DateProvider;
    }
  });

  // node_modules/supertokens-website/lib/build/utils/dateProvider/index.js
  var require_dateProvider = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/dateProvider/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.DateProviderReference = void 0;
      var defaultImplementation_1 = require_defaultImplementation3();
      var DateProviderReference = (
        /** @class */
        (function() {
          function DateProviderReference2(dateProviderInput) {
            if (dateProviderInput !== void 0) {
              this.dateProvider = dateProviderInput();
            } else {
              defaultImplementation_1.DateProvider.init();
              this.dateProvider = defaultImplementation_1.DateProvider.getReferenceOrThrow();
            }
          }
          DateProviderReference2.init = function(dateProviderInput) {
            if (DateProviderReference2.instance !== void 0) {
              return;
            }
            DateProviderReference2.instance = new DateProviderReference2(dateProviderInput);
          };
          DateProviderReference2.getReferenceOrThrow = function() {
            if (DateProviderReference2.instance === void 0) {
              throw new Error("SuperTokensDateProvider must be initialized before calling this method.");
            }
            return DateProviderReference2.instance;
          };
          return DateProviderReference2;
        })()
      );
      exports.DateProviderReference = DateProviderReference;
      exports.default = DateProviderReference;
    }
  });

  // node_modules/supertokens-website/lib/build/fetch.js
  var require_fetch = __commonJS({
    "node_modules/supertokens-website/lib/build/fetch.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.updateClockSkewUsingFrontToken = exports.fireSessionUpdateEventsIfNecessary = exports.setFrontToken = exports.getFrontToken = exports.setAntiCSRF = exports.saveLastAccessTokenUpdate = exports.getTokenForHeaderAuth = exports.setToken = exports.getStorageNameForToken = exports.getLocalSessionState = exports.onInvalidClaimResponse = exports.onTokenUpdate = exports.onUnauthorisedResponse = exports.FrontToken = exports.AntiCsrfToken = void 0;
      var processState_1 = require_processState();
      var version_1 = require_version();
      var cookieHandler_1 = require_cookieHandler();
      var windowHandler_1 = require_windowHandler();
      var lockFactory_1 = require_lockFactory();
      var logger_1 = require_logger();
      var dateProvider_1 = require_dateProvider();
      var AntiCsrfToken = (
        /** @class */
        (function() {
          function AntiCsrfToken2() {
          }
          AntiCsrfToken2.getToken = function(associatedAccessTokenUpdate) {
            return __awaiter(this, void 0, void 0, function() {
              var antiCsrf;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("AntiCsrfToken.getToken: called");
                    if (associatedAccessTokenUpdate === void 0) {
                      AntiCsrfToken2.tokenInfo = void 0;
                      (0, logger_1.logDebugMessage)("AntiCsrfToken.getToken: returning undefined");
                      return [2, void 0];
                    }
                    if (!(AntiCsrfToken2.tokenInfo === void 0)) return [3, 2];
                    return [4, getAntiCSRFToken()];
                  case 1:
                    antiCsrf = _a2.sent();
                    if (antiCsrf === null) {
                      (0, logger_1.logDebugMessage)("AntiCsrfToken.getToken: returning undefined");
                      return [2, void 0];
                    }
                    AntiCsrfToken2.tokenInfo = {
                      antiCsrf,
                      associatedAccessTokenUpdate
                    };
                    return [3, 4];
                  case 2:
                    if (!(AntiCsrfToken2.tokenInfo.associatedAccessTokenUpdate !== associatedAccessTokenUpdate))
                      return [3, 4];
                    AntiCsrfToken2.tokenInfo = void 0;
                    return [4, AntiCsrfToken2.getToken(associatedAccessTokenUpdate)];
                  case 3:
                    return [2, _a2.sent()];
                  case 4:
                    (0, logger_1.logDebugMessage)("AntiCsrfToken.getToken: returning: " + AntiCsrfToken2.tokenInfo.antiCsrf);
                    return [2, AntiCsrfToken2.tokenInfo.antiCsrf];
                }
              });
            });
          };
          AntiCsrfToken2.removeToken = function() {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("AntiCsrfToken.removeToken: called");
                    AntiCsrfToken2.tokenInfo = void 0;
                    return [4, setAntiCSRF(void 0)];
                  case 1:
                    _a2.sent();
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          };
          AntiCsrfToken2.setItem = function(associatedAccessTokenUpdate, antiCsrf) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    if (associatedAccessTokenUpdate === void 0) {
                      AntiCsrfToken2.tokenInfo = void 0;
                      return [
                        2
                        /*return*/
                      ];
                    }
                    (0, logger_1.logDebugMessage)("AntiCsrfToken.setItem: called");
                    return [4, setAntiCSRF(antiCsrf)];
                  case 1:
                    _a2.sent();
                    AntiCsrfToken2.tokenInfo = {
                      antiCsrf,
                      associatedAccessTokenUpdate
                    };
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          };
          return AntiCsrfToken2;
        })()
      );
      exports.AntiCsrfToken = AntiCsrfToken;
      var FrontToken = (
        /** @class */
        (function() {
          function FrontToken2() {
          }
          FrontToken2.getTokenInfo = function() {
            return __awaiter(this, void 0, void 0, function() {
              var frontToken, response;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("FrontToken.getTokenInfo: called");
                    return [4, getFrontToken()];
                  case 1:
                    frontToken = _a2.sent();
                    if (!(frontToken === null)) return [3, 5];
                    return [4, getLocalSessionState(false)];
                  case 2:
                    if (!(_a2.sent().status === "EXISTS")) return [3, 4];
                    return [
                      4,
                      new Promise(function(resolve2) {
                        FrontToken2.waiters.push(resolve2);
                      })
                    ];
                  case 3:
                    _a2.sent();
                    return [2, FrontToken2.getTokenInfo()];
                  case 4:
                    return [2, void 0];
                  case 5:
                    response = parseFrontToken(frontToken);
                    (0, logger_1.logDebugMessage)("FrontToken.getTokenInfo: returning ate: " + response.ate);
                    (0, logger_1.logDebugMessage)("FrontToken.getTokenInfo: returning uid: " + response.uid);
                    (0, logger_1.logDebugMessage)("FrontToken.getTokenInfo: returning up: " + response.up);
                    return [2, response];
                }
              });
            });
          };
          FrontToken2.removeToken = function() {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("FrontToken.removeToken: called");
                    return [4, setFrontToken(void 0)];
                  case 1:
                    _a2.sent();
                    return [4, setToken("access", "")];
                  case 2:
                    _a2.sent();
                    return [4, setToken("refresh", "")];
                  case 3:
                    _a2.sent();
                    return [4, AntiCsrfToken.removeToken()];
                  case 4:
                    _a2.sent();
                    FrontToken2.waiters.forEach(function(f) {
                      return f(void 0);
                    });
                    FrontToken2.waiters = [];
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          };
          FrontToken2.setItem = function(frontToken) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    return [4, saveLastAccessTokenUpdate()];
                  case 1:
                    _a2.sent();
                    if (frontToken === "remove") {
                      return [2, FrontToken2.removeToken()];
                    }
                    (0, logger_1.logDebugMessage)("FrontToken.setItem: called");
                    return [4, setFrontToken(frontToken)];
                  case 2:
                    _a2.sent();
                    FrontToken2.waiters.forEach(function(f) {
                      return f(void 0);
                    });
                    FrontToken2.waiters = [];
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          };
          FrontToken2.doesTokenExists = function() {
            return __awaiter(this, void 0, void 0, function() {
              var frontToken;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    return [4, getFrontTokenFromCookie()];
                  case 1:
                    frontToken = _a2.sent();
                    return [2, frontToken !== null];
                }
              });
            });
          };
          FrontToken2.waiters = [];
          return FrontToken2;
        })()
      );
      exports.FrontToken = FrontToken;
      var AuthHttpRequest = (
        /** @class */
        (function() {
          function AuthHttpRequest2() {
          }
          AuthHttpRequest2.init = function(config, recipeImpl) {
            (0, logger_1.logDebugMessage)("init: called");
            (0, logger_1.logDebugMessage)("init: Input apiBasePath: " + config.apiBasePath);
            (0, logger_1.logDebugMessage)("init: Input apiDomain: " + config.apiDomain);
            (0, logger_1.logDebugMessage)("init: Input autoAddCredentials: " + config.autoAddCredentials);
            (0, logger_1.logDebugMessage)("init: Input sessionTokenBackendDomain: " + config.sessionTokenBackendDomain);
            (0, logger_1.logDebugMessage)("init: Input isInIframe: " + config.isInIframe);
            (0, logger_1.logDebugMessage)("init: Input sessionExpiredStatusCode: " + config.sessionExpiredStatusCode);
            (0, logger_1.logDebugMessage)("init: Input sessionTokenFrontendDomain: " + config.sessionTokenFrontendDomain);
            (0, logger_1.logDebugMessage)("init: Input tokenTransferMethod: " + config.tokenTransferMethod);
            var fetchedWindow = windowHandler_1.default.getReferenceOrThrow().windowHandler.getWindowUnsafe();
            AuthHttpRequest2.env = fetchedWindow === void 0 || fetchedWindow.fetch === void 0 ? global : fetchedWindow;
            AuthHttpRequest2.refreshTokenUrl = config.apiDomain + config.apiBasePath + "/session/refresh";
            AuthHttpRequest2.signOutUrl = config.apiDomain + config.apiBasePath + "/signout";
            AuthHttpRequest2.rid = "session";
            AuthHttpRequest2.config = config;
            if (AuthHttpRequest2.env.__supertokensOriginalFetch === void 0) {
              (0, logger_1.logDebugMessage)("init: __supertokensOriginalFetch is undefined");
              AuthHttpRequest2.env.__supertokensOriginalFetch = AuthHttpRequest2.env.fetch.bind(AuthHttpRequest2.env);
              AuthHttpRequest2.env.__supertokensSessionRecipe = recipeImpl;
              AuthHttpRequest2.env.fetch = AuthHttpRequest2.env.__supertokensSessionRecipe.addFetchInterceptorsAndReturnModifiedFetch({
                originalFetch: AuthHttpRequest2.env.__supertokensOriginalFetch,
                userContext: {}
              });
              AuthHttpRequest2.env.__supertokensSessionRecipe.addXMLHttpRequestInterceptor({
                userContext: {}
              });
            }
            AuthHttpRequest2.recipeImpl = AuthHttpRequest2.env.__supertokensSessionRecipe;
            AuthHttpRequest2.initCalled = true;
          };
          var _a2;
          _a2 = AuthHttpRequest2;
          AuthHttpRequest2.initCalled = false;
          AuthHttpRequest2.doRequest = function(httpCall, config, url) {
            return __awaiter(void 0, void 0, void 0, function() {
              var doNotDoInterception, finalURL, origHeaders, accessToken, refreshToken, sessionRefreshAttempts, returnObj, preRequestLSS, clonedHeaders, configWithAntiCsrf, antiCsrfToken, transferMethod, response, errorMessage, retry;
              return __generator(_a2, function(_b) {
                switch (_b.label) {
                  case 0:
                    if (!AuthHttpRequest2.initCalled) {
                      throw Error("init function not called");
                    }
                    (0, logger_1.logDebugMessage)("doRequest: start of fetch interception");
                    doNotDoInterception = false;
                    try {
                      finalURL = void 0;
                      if (typeof url === "string") {
                        finalURL = url;
                      } else if (typeof url === "object") {
                        if (typeof url.url === "string") {
                          finalURL = url.url;
                        } else if (typeof url.href === "string") {
                          finalURL = url.href;
                        }
                      }
                      doNotDoInterception = !AuthHttpRequest2.recipeImpl.shouldDoInterceptionBasedOnUrl(
                        finalURL,
                        AuthHttpRequest2.config.apiDomain,
                        AuthHttpRequest2.config.sessionTokenBackendDomain
                      );
                    } catch (err) {
                      if (err.message === "Please provide a valid domain name") {
                        (0, logger_1.logDebugMessage)(
                          "doRequest: Trying shouldDoInterceptionBasedOnUrl with location.origin"
                        );
                        doNotDoInterception = !AuthHttpRequest2.recipeImpl.shouldDoInterceptionBasedOnUrl(
                          windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getOrigin(),
                          AuthHttpRequest2.config.apiDomain,
                          AuthHttpRequest2.config.sessionTokenBackendDomain
                        );
                      } else {
                        throw err;
                      }
                    }
                    (0, logger_1.logDebugMessage)("doRequest: Value of doNotDoInterception: " + doNotDoInterception);
                    if (!doNotDoInterception) return [3, 2];
                    (0, logger_1.logDebugMessage)("doRequest: Returning without interception");
                    return [4, httpCall(config)];
                  case 1:
                    return [2, _b.sent()];
                  case 2:
                    origHeaders = new Headers(
                      config !== void 0 && config.headers !== void 0 ? config.headers : url.headers
                    );
                    if (!origHeaders.has("Authorization")) return [3, 5];
                    return [4, getTokenForHeaderAuth("access")];
                  case 3:
                    accessToken = _b.sent();
                    return [4, getTokenForHeaderAuth("refresh")];
                  case 4:
                    refreshToken = _b.sent();
                    if (accessToken !== void 0 && refreshToken !== void 0 && origHeaders.get("Authorization") === "Bearer ".concat(accessToken)) {
                      (0, logger_1.logDebugMessage)(
                        "doRequest: Removing Authorization from user provided headers because it contains our access token"
                      );
                      origHeaders.delete("Authorization");
                    }
                    _b.label = 5;
                  case 5:
                    (0, logger_1.logDebugMessage)("doRequest: Interception started");
                    processState_1.ProcessState.getInstance().addState(
                      processState_1.PROCESS_STATE.CALLING_INTERCEPTION_REQUEST
                    );
                    sessionRefreshAttempts = 0;
                    returnObj = void 0;
                    _b.label = 6;
                  case 6:
                    if (false) return [3, 18];
                    return [4, getLocalSessionState(true)];
                  case 7:
                    preRequestLSS = _b.sent();
                    clonedHeaders = new Headers(origHeaders);
                    configWithAntiCsrf = __assign(__assign({}, config), { headers: clonedHeaders });
                    if (!(preRequestLSS.status === "EXISTS")) return [3, 9];
                    return [4, AntiCsrfToken.getToken(preRequestLSS.lastAccessTokenUpdate)];
                  case 8:
                    antiCsrfToken = _b.sent();
                    if (antiCsrfToken !== void 0) {
                      (0, logger_1.logDebugMessage)("doRequest: Adding anti-csrf token to request");
                      clonedHeaders.set("anti-csrf", antiCsrfToken);
                    }
                    _b.label = 9;
                  case 9:
                    if (AuthHttpRequest2.config.autoAddCredentials) {
                      (0, logger_1.logDebugMessage)("doRequest: Adding credentials include");
                      if (configWithAntiCsrf === void 0) {
                        configWithAntiCsrf = {
                          credentials: "include"
                        };
                      } else if (configWithAntiCsrf.credentials === void 0) {
                        configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), {
                          credentials: "include"
                        });
                      }
                    }
                    if (!clonedHeaders.has("rid")) {
                      (0, logger_1.logDebugMessage)("doRequest: Adding rid header: anti-csrf");
                      clonedHeaders.set("rid", "anti-csrf");
                    } else {
                      (0, logger_1.logDebugMessage)("doRequest: rid header was already there in request");
                    }
                    transferMethod = AuthHttpRequest2.config.tokenTransferMethod;
                    (0, logger_1.logDebugMessage)("doRequest: Adding st-auth-mode header: " + transferMethod);
                    clonedHeaders.set("st-auth-mode", transferMethod);
                    return [4, setAuthorizationHeaderIfRequired(clonedHeaders)];
                  case 10:
                    _b.sent();
                    (0, logger_1.logDebugMessage)("doRequest: Making user's http call");
                    return [4, httpCall(configWithAntiCsrf)];
                  case 11:
                    response = _b.sent();
                    (0, logger_1.logDebugMessage)("doRequest: User's http call ended");
                    return [4, saveTokensFromHeaders(response)];
                  case 12:
                    _b.sent();
                    fireSessionUpdateEventsIfNecessary(
                      preRequestLSS.status === "EXISTS",
                      response.status,
                      response.headers.get("front-token")
                    );
                    if (!(response.status === AuthHttpRequest2.config.sessionExpiredStatusCode))
                      return [3, 14];
                    (0, logger_1.logDebugMessage)("doRequest: Status code is: " + response.status);
                    if (sessionRefreshAttempts >= AuthHttpRequest2.config.maxRetryAttemptsForSessionRefresh) {
                      (0, logger_1.logDebugMessage)(
                        "doRequest: Maximum session refresh attempts reached. sessionRefreshAttempts: ".concat(sessionRefreshAttempts, ", maxRetryAttemptsForSessionRefresh: ").concat(AuthHttpRequest2.config.maxRetryAttemptsForSessionRefresh)
                      );
                      errorMessage = "Received a 401 response from ".concat(
                        url,
                        ". Attempted to refresh the session and retry the request with the updated session tokens "
                      ).concat(
                        AuthHttpRequest2.config.maxRetryAttemptsForSessionRefresh,
                        " times, but each attempt resulted in a 401 error. The maximum session refresh limit has been reached. Please investigate your API. To increase the session refresh attempts, update maxRetryAttemptsForSessionRefresh in the config."
                      );
                      console.error(errorMessage);
                      throw new Error(errorMessage);
                    }
                    return [4, onUnauthorisedResponse(preRequestLSS)];
                  case 13:
                    retry = _b.sent();
                    sessionRefreshAttempts++;
                    (0, logger_1.logDebugMessage)("doRequest: sessionRefreshAttempts: " + sessionRefreshAttempts);
                    if (retry.result !== "RETRY") {
                      (0, logger_1.logDebugMessage)("doRequest: Not retrying original request");
                      if (retry.error !== void 0) {
                        if (retry.error instanceof Response) {
                          returnObj = retry.error;
                        } else {
                          throw retry.error;
                        }
                      } else {
                        returnObj = response;
                      }
                      return [3, 18];
                    }
                    (0, logger_1.logDebugMessage)("doRequest: Retrying original request");
                    return [3, 17];
                  case 14:
                    if (!(response.status === AuthHttpRequest2.config.invalidClaimStatusCode))
                      return [3, 16];
                    return [4, onInvalidClaimResponse(response)];
                  case 15:
                    _b.sent();
                    _b.label = 16;
                  case 16:
                    return [2, response];
                  case 17:
                    return [3, 6];
                  case 18:
                    return [2, returnObj];
                }
              });
            });
          };
          AuthHttpRequest2.attemptRefreshingSession = function() {
            return __awaiter(void 0, void 0, void 0, function() {
              var preRequestLSS, refresh;
              return __generator(_a2, function(_b) {
                switch (_b.label) {
                  case 0:
                    if (!AuthHttpRequest2.initCalled) {
                      throw Error("init function not called");
                    }
                    return [4, getLocalSessionState(false)];
                  case 1:
                    preRequestLSS = _b.sent();
                    return [4, onUnauthorisedResponse(preRequestLSS)];
                  case 2:
                    refresh = _b.sent();
                    if (refresh.result === "API_ERROR") {
                      throw refresh.error;
                    }
                    return [2, refresh.result === "RETRY"];
                }
              });
            });
          };
          return AuthHttpRequest2;
        })()
      );
      exports.default = AuthHttpRequest;
      var LAST_ACCESS_TOKEN_UPDATE = "st-last-access-token-update";
      var REFRESH_TOKEN_NAME = "st-refresh-token";
      var ACCESS_TOKEN_NAME = "st-access-token";
      var ANTI_CSRF_NAME = "sAntiCsrf";
      var FRONT_TOKEN_NAME = "sFrontToken";
      function onUnauthorisedResponse(preRequestLSS) {
        return __awaiter(this, void 0, void 0, function() {
          var lock, postLockLSS, postLockSessionExists, preRequestSessionExists, sessionStatusChanged, accessTokenTimestampChanged, headers, antiCsrfToken, transferMethod, preAPIResult, response, isUnauthorised, errorMessage, error_1, postRequestLSS;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                return [4, lockFactory_1.default.getReferenceOrThrow().lockFactory()];
              case 1:
                lock = _b.sent();
                _b.label = 2;
              case 2:
                if (false) return [3, 23];
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: trying to acquire lock");
                return [4, lock.acquireLock("REFRESH_TOKEN_USE", 1e3)];
              case 3:
                if (!_b.sent()) return [3, 21];
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: lock acquired");
                _b.label = 4;
              case 4:
                _b.trys.push([4, 17, 19, 21]);
                return [4, getLocalSessionState(false)];
              case 5:
                postLockLSS = _b.sent();
                if (postLockLSS.status === "NOT_EXISTS") {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: Not refreshing because local session state is NOT_EXISTS"
                  );
                  AuthHttpRequest.config.onHandleEvent({
                    action: "UNAUTHORISED",
                    sessionExpiredOrRevoked: false,
                    userContext: {}
                  });
                  return [2, { result: "SESSION_EXPIRED" }];
                }
                postLockSessionExists = postLockLSS.status === "EXISTS";
                preRequestSessionExists = preRequestLSS.status === "EXISTS";
                sessionStatusChanged = postLockLSS.status !== preRequestLSS.status;
                accessTokenTimestampChanged = "lastAccessTokenUpdate" in postLockLSS && "lastAccessTokenUpdate" in preRequestLSS && postLockLSS.lastAccessTokenUpdate !== preRequestLSS.lastAccessTokenUpdate;
                if (sessionStatusChanged && postLockSessionExists) {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: Retrying early because session status has changed and postLockLSS.status is EXISTS"
                  );
                  return [2, { result: "RETRY" }];
                }
                if (postLockSessionExists && preRequestSessionExists && accessTokenTimestampChanged) {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: Retrying early because pre and post lastAccessTokenUpdate don't match"
                  );
                  return [2, { result: "RETRY" }];
                }
                headers = new Headers();
                if (!(preRequestLSS.status === "EXISTS")) return [3, 7];
                return [4, AntiCsrfToken.getToken(preRequestLSS.lastAccessTokenUpdate)];
              case 6:
                antiCsrfToken = _b.sent();
                if (antiCsrfToken !== void 0) {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: Adding anti-csrf token to refresh API call"
                  );
                  headers.set("anti-csrf", antiCsrfToken);
                }
                _b.label = 7;
              case 7:
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Adding rid and fdi-versions to refresh call header");
                headers.set("rid", AuthHttpRequest.rid);
                headers.set("fdi-version", version_1.supported_fdi.join(","));
                transferMethod = AuthHttpRequest.config.tokenTransferMethod;
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Adding st-auth-mode header: " + transferMethod);
                headers.set("st-auth-mode", transferMethod);
                return [4, setAuthorizationHeaderIfRequired(headers, true)];
              case 8:
                _b.sent();
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Calling refresh pre API hook");
                return [
                  4,
                  AuthHttpRequest.config.preAPIHook({
                    action: "REFRESH_SESSION",
                    requestInit: {
                      method: "post",
                      credentials: "include",
                      headers
                    },
                    url: AuthHttpRequest.refreshTokenUrl,
                    userContext: {}
                  })
                ];
              case 9:
                preAPIResult = _b.sent();
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Making refresh call");
                return [
                  4,
                  AuthHttpRequest.env.__supertokensOriginalFetch(preAPIResult.url, preAPIResult.requestInit)
                ];
              case 10:
                response = _b.sent();
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Refresh call ended");
                return [4, saveTokensFromHeaders(response)];
              case 11:
                _b.sent();
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Refresh status code is: " + response.status);
                isUnauthorised = response.status === AuthHttpRequest.config.sessionExpiredStatusCode;
                if (!(response.headers.get("front-token") === null)) return [3, 14];
                if (!isUnauthorised) return [3, 13];
                return [4, FrontToken.setItem("remove")];
              case 12:
                _b.sent();
                return [3, 14];
              case 13:
                if (response.status === 200) {
                  errorMessage = "The 'front-token' header is missing from a successful refresh-session response. The most likely causes are proxy settings (e.g.: 'front-token' missing from 'access-control-expose-headers' or a proxy stripping this header). Please investigate your API.";
                  console.error(errorMessage);
                  throw new Error(errorMessage);
                }
                _b.label = 14;
              case 14:
                fireSessionUpdateEventsIfNecessary(
                  preRequestLSS.status === "EXISTS",
                  response.status,
                  isUnauthorised && response.headers.get("front-token") === null ? "remove" : response.headers.get("front-token")
                );
                if (response.status >= 300) {
                  throw response;
                }
                return [
                  4,
                  AuthHttpRequest.config.postAPIHook({
                    action: "REFRESH_SESSION",
                    fetchResponse: response.clone(),
                    requestInit: preAPIResult.requestInit,
                    url: preAPIResult.url,
                    userContext: {}
                  })
                ];
              case 15:
                _b.sent();
                return [4, getLocalSessionState(false)];
              case 16:
                if (_b.sent().status === "NOT_EXISTS") {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: local session doesn't exist, so returning session expired"
                  );
                  return [2, { result: "SESSION_EXPIRED" }];
                }
                AuthHttpRequest.config.onHandleEvent({
                  action: "REFRESH_SESSION",
                  userContext: {}
                });
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Sending RETRY signal");
                return [2, { result: "RETRY" }];
              case 17:
                error_1 = _b.sent();
                return [4, getLocalSessionState(false)];
              case 18:
                if (_b.sent().status === "NOT_EXISTS") {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: local session doesn't exist, so returning session expired"
                  );
                  return [2, { result: "SESSION_EXPIRED", error: error_1 }];
                }
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: sending API_ERROR");
                return [2, { result: "API_ERROR", error: error_1 }];
              case 19:
                return [4, lock.releaseLock("REFRESH_TOKEN_USE")];
              case 20:
                _b.sent();
                (0, logger_1.logDebugMessage)("onUnauthorisedResponse: Released lock");
                return [
                  7
                  /*endfinally*/
                ];
              case 21:
                return [4, getLocalSessionState(false)];
              case 22:
                postRequestLSS = _b.sent();
                if (postRequestLSS.status === "NOT_EXISTS") {
                  (0, logger_1.logDebugMessage)(
                    "onUnauthorisedResponse: lock acquired failed and local session doesn't exist, so sending SESSION_EXPIRED"
                  );
                  return [2, { result: "SESSION_EXPIRED" }];
                } else {
                  if (postRequestLSS.status !== preRequestLSS.status || postRequestLSS.status === "EXISTS" && preRequestLSS.status === "EXISTS" && postRequestLSS.lastAccessTokenUpdate !== preRequestLSS.lastAccessTokenUpdate) {
                    (0, logger_1.logDebugMessage)(
                      "onUnauthorisedResponse: lock acquired failed and retrying early because pre and post lastAccessTokenUpdate don't match"
                    );
                    return [2, { result: "RETRY" }];
                  }
                }
                return [3, 2];
              case 23:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      exports.onUnauthorisedResponse = onUnauthorisedResponse;
      function onTokenUpdate() {
        (0, logger_1.logDebugMessage)("onTokenUpdate: firing ACCESS_TOKEN_PAYLOAD_UPDATED event");
        AuthHttpRequest.config.onHandleEvent({
          action: "ACCESS_TOKEN_PAYLOAD_UPDATED",
          userContext: {}
        });
      }
      exports.onTokenUpdate = onTokenUpdate;
      function onInvalidClaimResponse(response) {
        return __awaiter(this, void 0, void 0, function() {
          var claimValidationErrors, _b;
          return __generator(this, function(_c) {
            switch (_c.label) {
              case 0:
                _c.trys.push([0, 2, , 3]);
                return [
                  4,
                  AuthHttpRequest.recipeImpl.getInvalidClaimsFromResponse({
                    response,
                    userContext: {}
                  })
                ];
              case 1:
                claimValidationErrors = _c.sent();
                if (claimValidationErrors) {
                  AuthHttpRequest.config.onHandleEvent({
                    action: "API_INVALID_CLAIM",
                    claimValidationErrors,
                    userContext: {}
                  });
                }
                return [3, 3];
              case 2:
                _b = _c.sent();
                return [3, 3];
              case 3:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      exports.onInvalidClaimResponse = onInvalidClaimResponse;
      function getLocalSessionState(tryRefresh) {
        return __awaiter(this, void 0, void 0, function() {
          var lastAccessTokenUpdate, frontTokenExists, response, res, lastAccessTokenUpdate_1, frontTokenExists_1, errorMessage;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("getLocalSessionState: called");
                return [4, getFromCookies(LAST_ACCESS_TOKEN_UPDATE)];
              case 1:
                lastAccessTokenUpdate = _b.sent();
                return [4, FrontToken.doesTokenExists()];
              case 2:
                frontTokenExists = _b.sent();
                if (!(frontTokenExists && lastAccessTokenUpdate !== void 0)) return [3, 3];
                (0, logger_1.logDebugMessage)("getLocalSessionState: returning EXISTS since both frontToken and lastAccessTokenUpdate exists");
                return [2, { status: "EXISTS", lastAccessTokenUpdate }];
              case 3:
                if (!lastAccessTokenUpdate) return [3, 4];
                (0, logger_1.logDebugMessage)("getLocalSessionState: returning NOT_EXISTS since frontToken was cleared but lastAccessTokenUpdate exists");
                return [2, { status: "NOT_EXISTS" }];
              case 4:
                response = {
                  status: "MAY_EXIST"
                };
                if (!tryRefresh) return [3, 8];
                (0, logger_1.logDebugMessage)("getLocalSessionState: trying to refresh");
                return [4, onUnauthorisedResponse(response)];
              case 5:
                res = _b.sent();
                if (res.result !== "RETRY") {
                  (0, logger_1.logDebugMessage)(
                    "getLocalSessionState: return NOT_EXISTS in case error from backend" + res.result
                  );
                  return [
                    2,
                    {
                      status: "NOT_EXISTS"
                    }
                  ];
                }
                return [4, getFromCookies(LAST_ACCESS_TOKEN_UPDATE)];
              case 6:
                lastAccessTokenUpdate_1 = _b.sent();
                return [4, FrontToken.doesTokenExists()];
              case 7:
                frontTokenExists_1 = _b.sent();
                if (!frontTokenExists_1 || lastAccessTokenUpdate_1 === void 0) {
                  errorMessage = "Failed to retrieve local session state from cookies after a successful session refresh. This indicates a configuration error or that the browser is preventing cookie writes.";
                  console.error(errorMessage);
                  throw new Error(errorMessage);
                }
                (0, logger_1.logDebugMessage)("getLocalSessionState: returning EXISTS since both frontToken and lastAccessTokenUpdate exists post refresh");
                return [2, { status: "EXISTS", lastAccessTokenUpdate: lastAccessTokenUpdate_1 }];
              case 8:
                (0, logger_1.logDebugMessage)("getLocalSessionState: returning: " + response.status);
                return [2, response];
            }
          });
        });
      }
      exports.getLocalSessionState = getLocalSessionState;
      function getStorageNameForToken(tokenType) {
        switch (tokenType) {
          case "access":
            return ACCESS_TOKEN_NAME;
          case "refresh":
            return REFRESH_TOKEN_NAME;
        }
      }
      exports.getStorageNameForToken = getStorageNameForToken;
      function setToken(tokenType, value) {
        var name = getStorageNameForToken(tokenType);
        if (value !== "") {
          (0, logger_1.logDebugMessage)("setToken: saved ".concat(tokenType, " token into cookies"));
          return storeInCookies(name, value, Date.now() + 31536e5);
        } else {
          (0, logger_1.logDebugMessage)("setToken: cleared ".concat(tokenType, " token from cookies"));
          return storeInCookies(name, value, 0);
        }
      }
      exports.setToken = setToken;
      function storeInCookies(name, value, expiry) {
        var expires = "Fri, 31 Dec 9999 23:59:59 GMT";
        if (expiry !== Number.MAX_SAFE_INTEGER) {
          expires = new Date(expiry).toUTCString();
        }
        var domain = AuthHttpRequest.config.sessionTokenFrontendDomain;
        if (domain === "localhost" || domain === windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getHostName()) {
          return cookieHandler_1.default.getReferenceOrThrow().cookieHandler.setCookie(
            "".concat(name, "=").concat(value, ";expires=").concat(expires, ";path=/;samesite=").concat(AuthHttpRequest.config.isInIframe ? "none;secure" : "lax")
          );
        } else {
          return cookieHandler_1.default.getReferenceOrThrow().cookieHandler.setCookie(
            "".concat(name, "=").concat(value, ";expires=").concat(expires, ";domain=").concat(domain, ";path=/;samesite=").concat(AuthHttpRequest.config.isInIframe ? "none;secure" : "lax")
          );
        }
      }
      function getTokenForHeaderAuth(tokenType) {
        return __awaiter(this, void 0, void 0, function() {
          var name;
          return __generator(this, function(_b) {
            name = getStorageNameForToken(tokenType);
            return [2, getFromCookies(name)];
          });
        });
      }
      exports.getTokenForHeaderAuth = getTokenForHeaderAuth;
      function getFromCookies(name) {
        return __awaiter(this, void 0, void 0, function() {
          var value, _b, parts, last;
          return __generator(this, function(_c) {
            switch (_c.label) {
              case 0:
                _b = "; ";
                return [4, cookieHandler_1.default.getReferenceOrThrow().cookieHandler.getCookie()];
              case 1:
                value = _b + _c.sent();
                parts = value.split("; " + name + "=");
                if (parts.length >= 2) {
                  last = parts.pop();
                  if (last !== void 0) {
                    return [2, last.split(";").shift()];
                  }
                }
                return [2, void 0];
            }
          });
        });
      }
      function setAuthorizationHeaderIfRequired(clonedHeaders, addRefreshToken) {
        if (addRefreshToken === void 0) {
          addRefreshToken = false;
        }
        return __awaiter(this, void 0, void 0, function() {
          var accessToken, refreshToken;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("setTokenHeaders: adding existing tokens as header");
                return [4, getTokenForHeaderAuth("access")];
              case 1:
                accessToken = _b.sent();
                return [4, getTokenForHeaderAuth("refresh")];
              case 2:
                refreshToken = _b.sent();
                if ((addRefreshToken || accessToken !== void 0) && refreshToken !== void 0) {
                  if (clonedHeaders.has("Authorization")) {
                    (0, logger_1.logDebugMessage)(
                      "setAuthorizationHeaderIfRequired: Authorization header defined by the user, not adding"
                    );
                  } else {
                    (0, logger_1.logDebugMessage)(
                      "setAuthorizationHeaderIfRequired: added authorization header"
                    );
                    clonedHeaders.set(
                      "Authorization",
                      "Bearer ".concat(addRefreshToken ? refreshToken : accessToken)
                    );
                  }
                } else {
                  (0, logger_1.logDebugMessage)(
                    "setAuthorizationHeaderIfRequired: token for header based auth not found"
                  );
                }
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      function saveTokensFromHeaders(response) {
        return __awaiter(this, void 0, void 0, function() {
          var refreshToken, accessToken, frontToken, antiCsrfToken, tok;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Saving updated tokens from the response headers");
                refreshToken = response.headers.get("st-refresh-token");
                if (!(refreshToken !== null)) return [3, 2];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: saving new refresh token");
                return [4, setToken("refresh", refreshToken)];
              case 1:
                _b.sent();
                _b.label = 2;
              case 2:
                accessToken = response.headers.get("st-access-token");
                if (!(accessToken !== null)) return [3, 4];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: saving new access token");
                return [4, setToken("access", accessToken)];
              case 3:
                _b.sent();
                _b.label = 4;
              case 4:
                frontToken = response.headers.get("front-token");
                if (!(frontToken !== null)) return [3, 6];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Setting sFrontToken: " + frontToken);
                return [4, FrontToken.setItem(frontToken)];
              case 5:
                _b.sent();
                (0, exports.updateClockSkewUsingFrontToken)({ frontToken, responseHeaders: response.headers });
                _b.label = 6;
              case 6:
                antiCsrfToken = response.headers.get("anti-csrf");
                if (!(antiCsrfToken !== null)) return [3, 9];
                return [4, getLocalSessionState(false)];
              case 7:
                tok = _b.sent();
                if (!(tok.status === "EXISTS")) return [3, 9];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Setting anti-csrf token");
                return [4, AntiCsrfToken.setItem(tok.lastAccessTokenUpdate, antiCsrfToken)];
              case 8:
                _b.sent();
                _b.label = 9;
              case 9:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      var successfullySavedToCookies = void 0;
      function saveLastAccessTokenUpdate() {
        return __awaiter(this, void 0, void 0, function() {
          var now;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("saveLastAccessTokenUpdate: called");
                now = Date.now().toString();
                (0, logger_1.logDebugMessage)("saveLastAccessTokenUpdate: setting " + now);
                return [4, storeInCookies(LAST_ACCESS_TOKEN_UPDATE, now, Number.MAX_SAFE_INTEGER)];
              case 1:
                _b.sent();
                if (!(successfullySavedToCookies === void 0)) return [3, 3];
                return [4, getFromCookies(LAST_ACCESS_TOKEN_UPDATE)];
              case 2:
                successfullySavedToCookies = _b.sent() === now;
                _b.label = 3;
              case 3:
                if (successfullySavedToCookies === false) {
                  console.warn(
                    "Saving to cookies was not successful, this indicates a configuration error or the browser preventing us from writing the cookies."
                  );
                }
                return [4, storeInCookies("sIRTFrontend", "", 0)];
              case 4:
                _b.sent();
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      exports.saveLastAccessTokenUpdate = saveLastAccessTokenUpdate;
      function getAntiCSRFToken() {
        return __awaiter(this, void 0, void 0, function() {
          function getAntiCSRFromCookie() {
            return __awaiter(this, void 0, void 0, function() {
              var value, _b, parts, last, temp;
              return __generator(this, function(_c) {
                switch (_c.label) {
                  case 0:
                    _b = "; ";
                    return [
                      4,
                      cookieHandler_1.default.getReferenceOrThrow().cookieHandler.getCookie()
                    ];
                  case 1:
                    value = _b + _c.sent();
                    parts = value.split("; " + ANTI_CSRF_NAME + "=");
                    if (parts.length >= 2) {
                      last = parts.pop();
                      if (last !== void 0) {
                        temp = last.split(";").shift();
                        if (temp === void 0) {
                          return [2, null];
                        }
                        return [2, temp];
                      }
                    }
                    return [2, null];
                }
              });
            });
          }
          var fromCookie;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("getAntiCSRFToken: called");
                return [4, getLocalSessionState(true)];
              case 1:
                if (!(_b.sent().status === "EXISTS")) {
                  (0, logger_1.logDebugMessage)(
                    "getAntiCSRFToken: Returning because local session state != EXISTS"
                  );
                  return [2, null];
                }
                return [4, getAntiCSRFromCookie()];
              case 2:
                fromCookie = _b.sent();
                (0, logger_1.logDebugMessage)("getAntiCSRFToken: returning: " + fromCookie);
                return [2, fromCookie];
            }
          });
        });
      }
      function setAntiCSRF(antiCSRFToken) {
        return __awaiter(this, void 0, void 0, function() {
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("setAntiCSRF: called: " + antiCSRFToken);
                if (!(antiCSRFToken !== void 0)) return [3, 2];
                return [4, storeInCookies(ANTI_CSRF_NAME, antiCSRFToken, Number.MAX_SAFE_INTEGER)];
              case 1:
                _b.sent();
                return [3, 4];
              case 2:
                return [4, storeInCookies(ANTI_CSRF_NAME, "", 0)];
              case 3:
                _b.sent();
                _b.label = 4;
              case 4:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      exports.setAntiCSRF = setAntiCSRF;
      function getFrontTokenFromCookie() {
        return __awaiter(this, void 0, void 0, function() {
          var val;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("getFrontTokenFromCookie: called");
                return [4, getFromCookies(FRONT_TOKEN_NAME)];
              case 1:
                val = _b.sent();
                return [2, val === void 0 ? null : val];
            }
          });
        });
      }
      function parseFrontToken(frontToken) {
        return JSON.parse(decodeURIComponent(escape(atob(frontToken))));
      }
      function getFrontToken() {
        return __awaiter(this, void 0, void 0, function() {
          var fromCookie;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("getFrontToken: called");
                return [4, getLocalSessionState(true)];
              case 1:
                if (!(_b.sent().status === "EXISTS")) {
                  (0, logger_1.logDebugMessage)("getFrontToken: Returning because sIRTFrontend != EXISTS");
                  return [2, null];
                }
                return [4, getFrontTokenFromCookie()];
              case 2:
                fromCookie = _b.sent();
                (0, logger_1.logDebugMessage)("getFrontToken: returning: " + fromCookie);
                return [2, fromCookie];
            }
          });
        });
      }
      exports.getFrontToken = getFrontToken;
      function setFrontToken(frontToken) {
        return __awaiter(this, void 0, void 0, function() {
          var oldToken, oldPayload, newPayload;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("setFrontToken: called");
                return [4, getFrontTokenFromCookie()];
              case 1:
                oldToken = _b.sent();
                if (oldToken !== null && frontToken !== void 0) {
                  oldPayload = parseFrontToken(oldToken).up;
                  newPayload = parseFrontToken(frontToken).up;
                  if (JSON.stringify(oldPayload) !== JSON.stringify(newPayload)) {
                    onTokenUpdate();
                  }
                }
                if (!(frontToken === void 0)) return [3, 3];
                return [4, storeInCookies(FRONT_TOKEN_NAME, "", 0)];
              case 2:
                _b.sent();
                return [3, 5];
              case 3:
                return [4, storeInCookies(FRONT_TOKEN_NAME, frontToken, Number.MAX_SAFE_INTEGER)];
              case 4:
                _b.sent();
                _b.label = 5;
              case 5:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      exports.setFrontToken = setFrontToken;
      function fireSessionUpdateEventsIfNecessary(wasLoggedIn, status, frontTokenHeaderFromResponse) {
        if (frontTokenHeaderFromResponse === void 0 || frontTokenHeaderFromResponse === null) {
          (0, logger_1.logDebugMessage)(
            "fireSessionUpdateEventsIfNecessary returning early because the front token was not updated"
          );
          return;
        }
        var frontTokenExistsAfter = frontTokenHeaderFromResponse !== "remove";
        (0, logger_1.logDebugMessage)(
          "fireSessionUpdateEventsIfNecessary wasLoggedIn: ".concat(wasLoggedIn, " frontTokenExistsAfter: ").concat(frontTokenExistsAfter, " status: ").concat(status)
        );
        if (wasLoggedIn) {
          if (!frontTokenExistsAfter) {
            if (status === AuthHttpRequest.config.sessionExpiredStatusCode) {
              (0, logger_1.logDebugMessage)("onUnauthorisedResponse: firing UNAUTHORISED event");
              AuthHttpRequest.config.onHandleEvent({
                action: "UNAUTHORISED",
                sessionExpiredOrRevoked: true,
                userContext: {}
              });
            } else {
              (0, logger_1.logDebugMessage)("onUnauthorisedResponse: firing SIGN_OUT event");
              AuthHttpRequest.config.onHandleEvent({
                action: "SIGN_OUT",
                userContext: {}
              });
            }
          }
        } else if (frontTokenExistsAfter) {
          (0, logger_1.logDebugMessage)("onUnauthorisedResponse: firing SESSION_CREATED event");
          AuthHttpRequest.config.onHandleEvent({
            action: "SESSION_CREATED",
            userContext: {}
          });
        }
      }
      exports.fireSessionUpdateEventsIfNecessary = fireSessionUpdateEventsIfNecessary;
      var updateClockSkewUsingFrontToken = function(_b) {
        var frontToken = _b.frontToken, responseHeaders = _b.responseHeaders;
        (0, logger_1.logDebugMessage)("updateClockSkewUsingFrontToken: frontToken: " + frontToken);
        if (frontToken === null || frontToken === void 0 || frontToken === "remove") {
          (0, logger_1.logDebugMessage)(
            "updateClockSkewUsingFrontToken: the access token payload wasn't updated or is being removed, skipping clock skew update"
          );
          return;
        }
        var frontTokenPayload = parseFrontToken(frontToken);
        var clockSkewInMillis = AuthHttpRequest.recipeImpl.calculateClockSkewInMillis({
          accessTokenPayload: frontTokenPayload.up,
          responseHeaders
        });
        dateProvider_1.default.getReferenceOrThrow().dateProvider.setClientClockSkewInMillis(clockSkewInMillis);
        (0, logger_1.logDebugMessage)("updateClockSkewUsingFrontToken: Client clock synchronized successfully");
      };
      exports.updateClockSkewUsingFrontToken = updateClockSkewUsingFrontToken;
    }
  });

  // node_modules/supertokens-website/lib/build/utils/sessionClaimValidatorStore.js
  var require_sessionClaimValidatorStore = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/sessionClaimValidatorStore.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.SessionClaimValidatorStore = void 0;
      var SessionClaimValidatorStore = (
        /** @class */
        (function() {
          function SessionClaimValidatorStore2() {
          }
          SessionClaimValidatorStore2.claimValidatorsAddedByOtherRecipes = [];
          SessionClaimValidatorStore2.addClaimValidatorFromOtherRecipe = function(builder) {
            SessionClaimValidatorStore2.claimValidatorsAddedByOtherRecipes.push(builder);
          };
          SessionClaimValidatorStore2.getClaimValidatorsAddedByOtherRecipes = function() {
            return SessionClaimValidatorStore2.claimValidatorsAddedByOtherRecipes;
          };
          return SessionClaimValidatorStore2;
        })()
      );
      exports.SessionClaimValidatorStore = SessionClaimValidatorStore;
      exports.default = SessionClaimValidatorStore;
    }
  });

  // node_modules/supertokens-website/lib/build/utils/globalClaimValidators.js
  var require_globalClaimValidators = __commonJS({
    "node_modules/supertokens-website/lib/build/utils/globalClaimValidators.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.getGlobalClaimValidators = void 0;
      var _1 = require_utils();
      var fetch_1 = require_fetch();
      var sessionClaimValidatorStore_1 = require_sessionClaimValidatorStore();
      function getGlobalClaimValidators(overrideGlobalClaimValidators, userContext) {
        var normalisedUserContext = (0, _1.getNormalisedUserContext)(userContext);
        var claimValidatorsAddedByOtherRecipes = sessionClaimValidatorStore_1.default.getClaimValidatorsAddedByOtherRecipes();
        var globalClaimValidators = fetch_1.default.recipeImpl.getGlobalClaimValidators({
          claimValidatorsAddedByOtherRecipes,
          userContext: normalisedUserContext
        });
        var claimValidators = overrideGlobalClaimValidators !== void 0 ? overrideGlobalClaimValidators(globalClaimValidators, normalisedUserContext) : globalClaimValidators;
        return claimValidators;
      }
      exports.getGlobalClaimValidators = getGlobalClaimValidators;
    }
  });

  // node_modules/supertokens-website/utils/globalClaimValidators/index.js
  var require_globalClaimValidators2 = __commonJS({
    "node_modules/supertokens-website/utils/globalClaimValidators/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_globalClaimValidators());
    }
  });

  // node_modules/supertokens-web-js/lib/build/utils.js
  var require_utils2 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/utils.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.getPublicConfig = exports.getPublicPlugin = exports.applyPlugins = exports.normaliseUser = exports.normaliseUserResponse = exports.getGlobalClaimValidators = exports.getHashFromLocation = exports.getNormalisedUserContext = exports.checkForSSRErrorAndAppendIfNeeded = exports.getAllQueryParams = exports.getQueryParams = exports.isTest = exports.normaliseInputAppInfoOrThrowError = exports.appendQueryParamsToURL = void 0;
      var windowHandler_1 = require_windowHandler3();
      var constants_1 = require_constants();
      var normalisedURLDomain_1 = require_normalisedURLDomain();
      var normalisedURLPath_1 = require_normalisedURLPath();
      var types_1 = require_types();
      var globalClaimValidators_1 = require_globalClaimValidators2();
      function appendQueryParamsToURL(stringUrl, queryParams) {
        if (queryParams === void 0) {
          return stringUrl;
        }
        try {
          var url_1 = new URL(stringUrl);
          Object.entries(queryParams).forEach(function(_a2) {
            var key = _a2[0], value = _a2[1];
            url_1.searchParams.set(key, value);
          });
          return url_1.href;
        } catch (e) {
          var fakeDomain = stringUrl.startsWith("/") ? "http:localhost" : "http://localhost/";
          var url_2 = new URL("".concat(fakeDomain).concat(stringUrl));
          Object.entries(queryParams).forEach(function(_a2) {
            var key = _a2[0], value = _a2[1];
            url_2.searchParams.set(key, value);
          });
          return "".concat(url_2.pathname).concat(url_2.search);
        }
      }
      exports.appendQueryParamsToURL = appendQueryParamsToURL;
      function getNormalisedURLPathOrDefault(defaultPath, path) {
        if (path !== void 0) {
          return new normalisedURLPath_1.default(path);
        } else {
          return new normalisedURLPath_1.default(defaultPath);
        }
      }
      function normaliseInputAppInfoOrThrowError(appInfo) {
        if (appInfo === void 0) {
          throw new Error("Please provide the appInfo object when calling supertokens.init");
        }
        if (appInfo.apiDomain === void 0) {
          throw new Error("Please provide your apiDomain inside the appInfo object when calling supertokens.init");
        }
        if (appInfo.appName === void 0) {
          throw new Error("Please provide your appName inside the appInfo object when calling supertokens.init");
        }
        var apiGatewayPath = new normalisedURLPath_1.default("");
        if (appInfo.apiGatewayPath !== void 0) {
          apiGatewayPath = new normalisedURLPath_1.default(appInfo.apiGatewayPath);
        }
        return {
          appName: appInfo.appName,
          apiDomain: new normalisedURLDomain_1.default(appInfo.apiDomain),
          apiBasePath: apiGatewayPath.appendPath(
            getNormalisedURLPathOrDefault(constants_1.DEFAULT_API_BASE_PATH, appInfo.apiBasePath)
          )
        };
      }
      exports.normaliseInputAppInfoOrThrowError = normaliseInputAppInfoOrThrowError;
      function isTest() {
        try {
          return process.env.TEST_MODE === "testing";
        } catch (err) {
          return false;
        }
      }
      exports.isTest = isTest;
      function getQueryParams(param) {
        var urlParams = new URLSearchParams(
          windowHandler_1.WindowHandlerReference.getReferenceOrThrow().windowHandler.location.getSearch()
        );
        var queryParam = urlParams.get(param);
        if (queryParam === null) {
          return void 0;
        }
        return queryParam;
      }
      exports.getQueryParams = getQueryParams;
      function getAllQueryParams() {
        return new URLSearchParams(
          windowHandler_1.WindowHandlerReference.getReferenceOrThrow().windowHandler.location.getSearch()
        );
      }
      exports.getAllQueryParams = getAllQueryParams;
      function checkForSSRErrorAndAppendIfNeeded(error) {
        if (typeof window === "undefined") {
          error = error + constants_1.SSR_ERROR;
        }
        return error;
      }
      exports.checkForSSRErrorAndAppendIfNeeded = checkForSSRErrorAndAppendIfNeeded;
      function getNormalisedUserContext(userContext) {
        return userContext === void 0 ? {} : userContext;
      }
      exports.getNormalisedUserContext = getNormalisedUserContext;
      function getHashFromLocation() {
        return windowHandler_1.WindowHandlerReference.getReferenceOrThrow().windowHandler.location.getHash().substring(1);
      }
      exports.getHashFromLocation = getHashFromLocation;
      function getGlobalClaimValidators(_a2) {
        var overrideGlobalClaimValidators = _a2.overrideGlobalClaimValidators, userContext = _a2.userContext;
        return (0, globalClaimValidators_1.getGlobalClaimValidators)(overrideGlobalClaimValidators, userContext);
      }
      exports.getGlobalClaimValidators = getGlobalClaimValidators;
      function normaliseUserResponse(recipeId, response) {
        if ("createdNewRecipeUser" in response) {
          return response;
        }
        return {
          createdNewRecipeUser: response.createdNewUser,
          user: normaliseUser(recipeId, response.user)
        };
      }
      exports.normaliseUserResponse = normaliseUserResponse;
      function normaliseUser(recipeId, responseUser) {
        if ("loginMethods" in responseUser) {
          return responseUser;
        }
        var emails = responseUser.email !== void 0 ? [responseUser.email] : [];
        var phoneNumbers = responseUser.phoneNumber !== void 0 ? [responseUser.phoneNumber] : [];
        var thirdParty = responseUser.thirdParty !== void 0 ? [responseUser.thirdParty] : [];
        var webauthn = responseUser.webauthn !== void 0 ? responseUser.webauthn : { credentialIds: [] };
        return {
          id: responseUser.id,
          emails,
          phoneNumbers,
          thirdParty,
          webauthn,
          isPrimaryUser: false,
          tenantIds: responseUser.tenantIds,
          timeJoined: responseUser.timeJoined,
          loginMethods: [
            {
              recipeId,
              recipeUserId: responseUser.id,
              timeJoined: responseUser.timeJoined,
              tenantIds: responseUser.tenantIds,
              email: responseUser.email,
              phoneNumber: responseUser.email
            }
          ]
        };
      }
      exports.normaliseUser = normaliseUser;
      function applyPlugins(recipeId, config, plugins) {
        var _a2;
        var _config = __assign({}, config !== null && config !== void 0 ? config : {});
        var functionLayers = [(_a2 = _config.override) === null || _a2 === void 0 ? void 0 : _a2.functions];
        for (var _i = 0, plugins_1 = plugins; _i < plugins_1.length; _i++) {
          var plugin = plugins_1[_i];
          var overrides = plugin[recipeId];
          if (overrides) {
            _config = __assign({}, overrides.config ? overrides.config(_config) : _config);
            if (overrides.functions !== void 0) {
              functionLayers.push(overrides.functions);
            }
          }
        }
        functionLayers = functionLayers.reverse().filter(function(layer) {
          return layer !== void 0;
        });
        if (functionLayers.length > 0) {
          _config.override = __assign(__assign({}, _config.override), {
            functions: function(oI, builder) {
              for (var _i2 = 0, functionLayers_1 = functionLayers; _i2 < functionLayers_1.length; _i2++) {
                var layer = functionLayers_1[_i2];
                builder.override(layer);
              }
              return oI;
            }
          });
        }
        return _config;
      }
      exports.applyPlugins = applyPlugins;
      function getPublicPlugin(plugin) {
        return {
          id: plugin.id,
          initialized: plugin.init ? false : true,
          version: plugin.version,
          exports: plugin.exports,
          compatibleWebJSSDKVersions: plugin.compatibleWebJSSDKVersions
        };
      }
      exports.getPublicPlugin = getPublicPlugin;
      function getPublicConfig(config) {
        var configKeys = Object.keys(config);
        var publicConfig = configKeys.reduce(function(acc, key) {
          var _a2;
          if (types_1.nonPublicConfigProperties.includes(key)) {
            return acc;
          } else {
            return __assign(__assign({}, acc), (_a2 = {}, _a2[key] = config[key], _a2));
          }
        }, {});
        return publicConfig;
      }
      exports.getPublicConfig = getPublicConfig;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/recipeModule/index.js
  var require_recipeModule = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/recipeModule/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      var RecipeModule = (
        /** @class */
        /* @__PURE__ */ (function() {
          function RecipeModule2(config) {
            this.config = config;
          }
          return RecipeModule2;
        })()
      );
      exports.default = RecipeModule;
    }
  });

  // node_modules/supertokens-website/lib/build/axiosError.js
  var require_axiosError = __commonJS({
    "node_modules/supertokens-website/lib/build/axiosError.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.createAxiosErrorFromFetchResp = void 0;
      function enhanceAxiosError(error, config, code, request2, response) {
        error.config = config;
        if (code) {
          error.code = code;
        }
        error.request = request2;
        error.response = response;
        error.isAxiosError = true;
        error.toJSON = function toJSON() {
          return {
            // Standard
            message: this.message,
            name: this.name,
            // Microsoft
            description: this.description,
            number: this.number,
            // Mozilla
            fileName: this.fileName,
            lineNumber: this.lineNumber,
            columnNumber: this.columnNumber,
            stack: this.stack,
            // Axios
            config: this.config,
            code: this.code
          };
        };
        return error;
      }
      function createAxiosErrorFromFetchResp(responseOrError) {
        return __awaiter(this, void 0, void 0, function() {
          var config, isResponse, axiosResponse, contentType, data, _a2;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                config = {
                  url: responseOrError.url,
                  headers: responseOrError.headers
                };
                isResponse = "status" in responseOrError;
                if (!isResponse) return [3, 12];
                contentType = responseOrError.headers.get("content-type");
                data = void 0;
                if (!(contentType === null)) return [3, 5];
                _b.label = 1;
              case 1:
                _b.trys.push([1, 3, , 4]);
                return [4, responseOrError.text()];
              case 2:
                data = _b.sent();
                return [3, 4];
              case 3:
                _a2 = _b.sent();
                data = "";
                return [3, 4];
              case 4:
                return [3, 11];
              case 5:
                if (!contentType.includes("application/json")) return [3, 7];
                return [4, responseOrError.json()];
              case 6:
                data = _b.sent();
                return [3, 11];
              case 7:
                if (!contentType.includes("text/")) return [3, 9];
                return [4, responseOrError.text()];
              case 8:
                data = _b.sent();
                return [3, 11];
              case 9:
                return [4, responseOrError.blob()];
              case 10:
                data = _b.sent();
                _b.label = 11;
              case 11:
                axiosResponse = {
                  data,
                  status: responseOrError.status,
                  statusText: responseOrError.statusText,
                  headers: responseOrError.headers,
                  config,
                  request: void 0
                };
                _b.label = 12;
              case 12:
                return [
                  2,
                  enhanceAxiosError(
                    isResponse ? new Error("Request failed with status code " + responseOrError.status) : responseOrError,
                    config,
                    responseOrError.code,
                    void 0,
                    axiosResponse
                  )
                ];
            }
          });
        });
      }
      exports.createAxiosErrorFromFetchResp = createAxiosErrorFromFetchResp;
    }
  });

  // node_modules/supertokens-website/lib/build/axios.js
  var require_axios = __commonJS({
    "node_modules/supertokens-website/lib/build/axios.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.responseErrorInterceptor = exports.responseInterceptor = exports.interceptorFunctionRequestFulfilled = void 0;
      var axiosError_1 = require_axiosError();
      var fetch_1 = require_fetch();
      var processState_1 = require_processState();
      var windowHandler_1 = require_windowHandler();
      var logger_1 = require_logger();
      function incrementSessionRefreshAttemptCount(config) {
        if (config.__supertokensSessionRefreshAttempts === void 0) {
          config.__supertokensSessionRefreshAttempts = 0;
        }
        config.__supertokensSessionRefreshAttempts++;
      }
      function hasExceededMaxSessionRefreshAttempts(config) {
        if (config.__supertokensSessionRefreshAttempts === void 0) {
          config.__supertokensSessionRefreshAttempts = 0;
        }
        return config.__supertokensSessionRefreshAttempts >= fetch_1.default.config.maxRetryAttemptsForSessionRefresh;
      }
      function getUrlFromConfig(config) {
        var url = config.url === void 0 ? "" : config.url;
        var baseURL = config.baseURL;
        if (baseURL !== void 0) {
          if (url.charAt(0) === "/" && baseURL.charAt(baseURL.length - 1) === "/") {
            url = baseURL + url.substr(1);
          } else if (url.charAt(0) !== "/" && baseURL.charAt(baseURL.length - 1) !== "/") {
            url = baseURL + "/" + url;
          } else {
            url = baseURL + url;
          }
        }
        return url;
      }
      function interceptorFunctionRequestFulfilled(config) {
        return __awaiter(this, void 0, void 0, function() {
          var url, doNotDoInterception, preRequestLSS, configWithAntiCsrf, antiCsrfToken, transferMethod;
          return __generator(this, function(_a2) {
            switch (_a2.label) {
              case 0:
                (0, logger_1.logDebugMessage)("interceptorFunctionRequestFulfilled: started axios interception");
                url = getUrlFromConfig(config);
                doNotDoInterception = false;
                try {
                  doNotDoInterception = typeof url === "string" && !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                    url,
                    fetch_1.default.config.apiDomain,
                    fetch_1.default.config.sessionTokenBackendDomain
                  );
                } catch (err) {
                  if (err.message === "Please provide a valid domain name") {
                    (0, logger_1.logDebugMessage)(
                      "interceptorFunctionRequestFulfilled: Trying shouldDoInterceptionBasedOnUrl with location.origin"
                    );
                    doNotDoInterception = !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                      windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getOrigin(),
                      fetch_1.default.config.apiDomain,
                      fetch_1.default.config.sessionTokenBackendDomain
                    );
                  } else {
                    throw err;
                  }
                }
                (0, logger_1.logDebugMessage)("interceptorFunctionRequestFulfilled: Value of doNotDoInterception: " + doNotDoInterception);
                if (doNotDoInterception) {
                  (0, logger_1.logDebugMessage)(
                    "interceptorFunctionRequestFulfilled: Returning config unchanged"
                  );
                  return [2, config];
                }
                (0, logger_1.logDebugMessage)("interceptorFunctionRequestFulfilled: Modifying config");
                processState_1.ProcessState.getInstance().addState(
                  processState_1.PROCESS_STATE.CALLING_INTERCEPTION_REQUEST
                );
                return [4, (0, fetch_1.getLocalSessionState)(true)];
              case 1:
                preRequestLSS = _a2.sent();
                configWithAntiCsrf = config;
                if (!(preRequestLSS.status === "EXISTS")) return [3, 3];
                return [4, fetch_1.AntiCsrfToken.getToken(preRequestLSS.lastAccessTokenUpdate)];
              case 2:
                antiCsrfToken = _a2.sent();
                if (antiCsrfToken !== void 0) {
                  (0, logger_1.logDebugMessage)(
                    "interceptorFunctionRequestFulfilled: Adding anti-csrf token to request"
                  );
                  configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), {
                    headers: configWithAntiCsrf === void 0 ? {
                      "anti-csrf": antiCsrfToken
                    } : __assign(__assign({}, configWithAntiCsrf.headers), { "anti-csrf": antiCsrfToken })
                  });
                }
                _a2.label = 3;
              case 3:
                if (fetch_1.default.config.autoAddCredentials && configWithAntiCsrf.withCredentials === void 0) {
                  (0, logger_1.logDebugMessage)(
                    "interceptorFunctionRequestFulfilled: Adding credentials include"
                  );
                  configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), { withCredentials: true });
                }
                (0, logger_1.logDebugMessage)("interceptorFunctionRequestFulfilled: Adding rid header: anti-csrf (it may be overriden by the user's provided rid)");
                configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), {
                  headers: configWithAntiCsrf === void 0 ? {
                    rid: "anti-csrf"
                  } : __assign({ rid: "anti-csrf" }, configWithAntiCsrf.headers)
                });
                transferMethod = fetch_1.default.config.tokenTransferMethod;
                (0, logger_1.logDebugMessage)("interceptorFunctionRequestFulfilled: Adding st-auth-mode header: " + transferMethod);
                configWithAntiCsrf.headers["st-auth-mode"] = transferMethod;
                return [4, removeAuthHeaderIfMatchesLocalToken(configWithAntiCsrf)];
              case 4:
                configWithAntiCsrf = _a2.sent();
                return [4, setAuthorizationHeaderIfRequired(configWithAntiCsrf)];
              case 5:
                _a2.sent();
                (0, logger_1.logDebugMessage)("interceptorFunctionRequestFulfilled: returning modified config");
                return [2, configWithAntiCsrf];
            }
          });
        });
      }
      exports.interceptorFunctionRequestFulfilled = interceptorFunctionRequestFulfilled;
      function responseInterceptor(axiosInstance) {
        var _this = this;
        return function(response) {
          return __awaiter(_this, void 0, void 0, function() {
            var doNotDoInterception, url, preRequestLSS, config;
            return __generator(this, function(_a2) {
              switch (_a2.label) {
                case 0:
                  doNotDoInterception = false;
                  if (!fetch_1.default.initCalled) {
                    throw new Error("init function not called");
                  }
                  (0, logger_1.logDebugMessage)("responseInterceptor: started");
                  (0, logger_1.logDebugMessage)("responseInterceptor: already intercepted: " + response.headers["x-supertokens-xhr-intercepted"]);
                  url = getUrlFromConfig(response.config);
                  try {
                    doNotDoInterception = typeof url === "string" && !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                      url,
                      fetch_1.default.config.apiDomain,
                      fetch_1.default.config.sessionTokenBackendDomain
                    ) || !!response.headers["x-supertokens-xhr-intercepted"];
                  } catch (err) {
                    if (err.message === "Please provide a valid domain name") {
                      (0, logger_1.logDebugMessage)(
                        "responseInterceptor: Trying shouldDoInterceptionBasedOnUrl with location.origin"
                      );
                      doNotDoInterception = !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                        windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getOrigin(),
                        fetch_1.default.config.apiDomain,
                        fetch_1.default.config.sessionTokenBackendDomain
                      ) || !!response.headers["x-supertokens-xhr-intercepted"];
                    } else {
                      throw err;
                    }
                  }
                  (0, logger_1.logDebugMessage)("responseInterceptor: Value of doNotDoInterception: " + doNotDoInterception);
                  if (doNotDoInterception) {
                    (0, logger_1.logDebugMessage)("responseInterceptor: Returning without interception");
                    return [2, response];
                  }
                  (0, logger_1.logDebugMessage)("responseInterceptor: Interception started");
                  processState_1.ProcessState.getInstance().addState(
                    processState_1.PROCESS_STATE.CALLING_INTERCEPTION_RESPONSE
                  );
                  return [4, (0, fetch_1.getLocalSessionState)(false)];
                case 1:
                  preRequestLSS = _a2.sent();
                  return [4, saveTokensFromHeaders(response)];
                case 2:
                  _a2.sent();
                  (0, fetch_1.fireSessionUpdateEventsIfNecessary)(preRequestLSS.status === "EXISTS", response.status, response.headers["front-token"]);
                  if (!(response.status === fetch_1.default.config.sessionExpiredStatusCode))
                    return [3, 3];
                  (0, logger_1.logDebugMessage)("responseInterceptor: Status code is: " + response.status);
                  config = response.config;
                  return [
                    2,
                    AuthHttpRequest.doRequest(
                      function(config2) {
                        return axiosInstance(config2);
                      },
                      config,
                      url,
                      response,
                      void 0,
                      true
                    )
                  ];
                case 3:
                  if (!(response.status === fetch_1.default.config.invalidClaimStatusCode))
                    return [3, 5];
                  return [4, (0, fetch_1.onInvalidClaimResponse)(response)];
                case 4:
                  _a2.sent();
                  _a2.label = 5;
                case 5:
                  return [2, response];
              }
            });
          });
        };
      }
      exports.responseInterceptor = responseInterceptor;
      function responseErrorInterceptor(axiosInstance) {
        var _this = this;
        return function(error) {
          return __awaiter(_this, void 0, void 0, function() {
            var config;
            return __generator(this, function(_a2) {
              switch (_a2.label) {
                case 0:
                  (0, logger_1.logDebugMessage)("responseErrorInterceptor: called");
                  (0, logger_1.logDebugMessage)("responseErrorInterceptor: already intercepted: " + (error.response && error.response.headers["x-supertokens-xhr-intercepted"]));
                  if (error.response === void 0 || error.response.headers["x-supertokens-xhr-intercepted"]) {
                    throw error;
                  }
                  if (!(error.response !== void 0 && error.response.status === fetch_1.default.config.sessionExpiredStatusCode))
                    return [3, 1];
                  (0, logger_1.logDebugMessage)("responseErrorInterceptor: Status code is: " + error.response.status);
                  config = error.config;
                  return [
                    2,
                    AuthHttpRequest.doRequest(
                      function(config2) {
                        return axiosInstance(config2);
                      },
                      config,
                      getUrlFromConfig(config),
                      void 0,
                      error,
                      true
                    )
                  ];
                case 1:
                  if (!(error.response !== void 0 && error.response.status === fetch_1.default.config.invalidClaimStatusCode))
                    return [3, 3];
                  return [4, (0, fetch_1.onInvalidClaimResponse)(error.response)];
                case 2:
                  _a2.sent();
                  _a2.label = 3;
                case 3:
                  throw error;
              }
            });
          });
        };
      }
      exports.responseErrorInterceptor = responseErrorInterceptor;
      var AuthHttpRequest = (
        /** @class */
        (function() {
          function AuthHttpRequest2() {
          }
          var _a2;
          _a2 = AuthHttpRequest2;
          AuthHttpRequest2.doRequest = function(httpCall, config, url, prevResponse, prevError, viaInterceptor) {
            if (viaInterceptor === void 0) {
              viaInterceptor = false;
            }
            return __awaiter(void 0, void 0, void 0, function() {
              var doNotDoInterception, returnObj, preRequestLSS, configWithAntiCsrf, antiCsrfToken, transferMethod, localPrevError, localPrevResponse, response, _b, err_1, response, errorMessage, refreshResult, _c;
              return __generator(_a2, function(_d) {
                switch (_d.label) {
                  case 0:
                    if (!fetch_1.default.initCalled) {
                      throw Error("init function not called");
                    }
                    (0, logger_1.logDebugMessage)("doRequest: called");
                    doNotDoInterception = false;
                    try {
                      doNotDoInterception = typeof url === "string" && !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                        url,
                        fetch_1.default.config.apiDomain,
                        fetch_1.default.config.sessionTokenBackendDomain
                      ) && viaInterceptor;
                    } catch (err) {
                      if (err.message === "Please provide a valid domain name") {
                        (0, logger_1.logDebugMessage)(
                          "doRequest: Trying shouldDoInterceptionBasedOnUrl with location.origin"
                        );
                        doNotDoInterception = !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                          windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getOrigin(),
                          fetch_1.default.config.apiDomain,
                          fetch_1.default.config.sessionTokenBackendDomain
                        ) && viaInterceptor;
                      } else {
                        throw err;
                      }
                    }
                    (0, logger_1.logDebugMessage)("doRequest: Value of doNotDoInterception: " + doNotDoInterception);
                    if (!doNotDoInterception) return [3, 2];
                    (0, logger_1.logDebugMessage)("doRequest: Returning without interception");
                    if (prevError !== void 0) {
                      throw prevError;
                    } else if (prevResponse !== void 0) {
                      return [2, prevResponse];
                    }
                    return [4, httpCall(config)];
                  case 1:
                    return [2, _d.sent()];
                  case 2:
                    (0, logger_1.logDebugMessage)("doRequest: Interception started");
                    return [4, removeAuthHeaderIfMatchesLocalToken(config)];
                  case 3:
                    config = _d.sent();
                    returnObj = void 0;
                    _d.label = 4;
                  case 4:
                    if (false) return [3, 28];
                    return [4, (0, fetch_1.getLocalSessionState)(true)];
                  case 5:
                    preRequestLSS = _d.sent();
                    configWithAntiCsrf = config;
                    if (!(preRequestLSS.status === "EXISTS")) return [3, 7];
                    return [4, fetch_1.AntiCsrfToken.getToken(preRequestLSS.lastAccessTokenUpdate)];
                  case 6:
                    antiCsrfToken = _d.sent();
                    if (antiCsrfToken !== void 0) {
                      (0, logger_1.logDebugMessage)("doRequest: Adding anti-csrf token to request");
                      configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), {
                        headers: configWithAntiCsrf === void 0 ? {
                          "anti-csrf": antiCsrfToken
                        } : __assign(__assign({}, configWithAntiCsrf.headers), {
                          "anti-csrf": antiCsrfToken
                        })
                      });
                    }
                    _d.label = 7;
                  case 7:
                    if (fetch_1.default.config.autoAddCredentials && configWithAntiCsrf.withCredentials === void 0) {
                      (0, logger_1.logDebugMessage)("doRequest: Adding credentials include");
                      configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), { withCredentials: true });
                    }
                    (0, logger_1.logDebugMessage)("doRequest: Adding rid header: anti-csrf (May get overriden by user's rid)");
                    configWithAntiCsrf = __assign(__assign({}, configWithAntiCsrf), {
                      headers: configWithAntiCsrf === void 0 ? {
                        rid: "anti-csrf"
                      } : __assign({ rid: "anti-csrf" }, configWithAntiCsrf.headers)
                    });
                    transferMethod = fetch_1.default.config.tokenTransferMethod;
                    (0, logger_1.logDebugMessage)("doRequest: Adding st-auth-mode header: " + transferMethod);
                    configWithAntiCsrf.headers["st-auth-mode"] = transferMethod;
                    return [4, setAuthorizationHeaderIfRequired(configWithAntiCsrf)];
                  case 8:
                    _d.sent();
                    _d.label = 9;
                  case 9:
                    _d.trys.push([9, 14, , 27]);
                    localPrevError = prevError;
                    localPrevResponse = prevResponse;
                    prevError = void 0;
                    prevResponse = void 0;
                    if (localPrevError !== void 0) {
                      (0, logger_1.logDebugMessage)(
                        "doRequest: Not making call because localPrevError is not undefined"
                      );
                      throw localPrevError;
                    }
                    if (localPrevResponse !== void 0) {
                      (0, logger_1.logDebugMessage)(
                        "doRequest: Not making call because localPrevResponse is not undefined"
                      );
                    } else {
                      (0, logger_1.logDebugMessage)("doRequest: Making user's http call");
                    }
                    if (!(localPrevResponse === void 0)) return [3, 11];
                    return [4, httpCall(configWithAntiCsrf)];
                  case 10:
                    _b = _d.sent();
                    return [3, 12];
                  case 11:
                    _b = localPrevResponse;
                    _d.label = 12;
                  case 12:
                    response = _b;
                    (0, logger_1.logDebugMessage)("doRequest: User's http call ended");
                    return [4, saveTokensFromHeaders(response)];
                  case 13:
                    _d.sent();
                    (0, fetch_1.fireSessionUpdateEventsIfNecessary)(preRequestLSS.status === "EXISTS", response.status, response.headers["front-token"]);
                    return [2, response];
                  case 14:
                    err_1 = _d.sent();
                    response = err_1.response;
                    if (!(response !== void 0)) return [3, 25];
                    return [4, saveTokensFromHeaders(response)];
                  case 15:
                    _d.sent();
                    (0, fetch_1.fireSessionUpdateEventsIfNecessary)(preRequestLSS.status === "EXISTS", response.status, response.headers["front-token"]);
                    if (!(response.status === fetch_1.default.config.sessionExpiredStatusCode))
                      return [3, 21];
                    (0, logger_1.logDebugMessage)("doRequest: Status code is: " + response.status);
                    if (hasExceededMaxSessionRefreshAttempts(config)) {
                      (0, logger_1.logDebugMessage)(
                        "doRequest: Maximum session refresh attempts reached. sessionRefreshAttempts: ".concat(
                          config.__supertokensSessionRefreshAttempts,
                          ", maxRetryAttemptsForSessionRefresh: "
                        ).concat(fetch_1.default.config.maxRetryAttemptsForSessionRefresh)
                      );
                      errorMessage = "Received a 401 response from ".concat(
                        url,
                        ". Attempted to refresh the session and retry the request with the updated session tokens "
                      ).concat(
                        fetch_1.default.config.maxRetryAttemptsForSessionRefresh,
                        " times, but each attempt resulted in a 401 error. The maximum session refresh limit has been reached. Please investigate your API. To increase the session refresh attempts, update maxRetryAttemptsForSessionRefresh in the config."
                      );
                      console.error(errorMessage);
                      throw new Error(errorMessage);
                    }
                    return [4, (0, fetch_1.onUnauthorisedResponse)(preRequestLSS)];
                  case 16:
                    refreshResult = _d.sent();
                    incrementSessionRefreshAttemptCount(config);
                    (0, logger_1.logDebugMessage)("doRequest: sessionRefreshAttempts: " + config.__supertokensSessionRefreshAttempts);
                    if (!(refreshResult.result !== "RETRY")) return [3, 20];
                    (0, logger_1.logDebugMessage)("doRequest: Not retrying original request");
                    if (!(refreshResult.error !== void 0)) return [3, 18];
                    return [4, (0, axiosError_1.createAxiosErrorFromFetchResp)(refreshResult.error)];
                  case 17:
                    _c = _d.sent();
                    return [3, 19];
                  case 18:
                    _c = err_1;
                    _d.label = 19;
                  case 19:
                    returnObj = _c;
                    return [3, 28];
                  case 20:
                    (0, logger_1.logDebugMessage)("doRequest: Retrying original request");
                    return [3, 24];
                  case 21:
                    if (!(response.status === fetch_1.default.config.invalidClaimStatusCode))
                      return [3, 23];
                    return [4, (0, fetch_1.onInvalidClaimResponse)(response)];
                  case 22:
                    _d.sent();
                    _d.label = 23;
                  case 23:
                    throw err_1;
                  case 24:
                    return [3, 26];
                  case 25:
                    throw err_1;
                  case 26:
                    return [3, 27];
                  case 27:
                    return [3, 4];
                  case 28:
                    throw returnObj;
                }
              });
            });
          };
          return AuthHttpRequest2;
        })()
      );
      exports.default = AuthHttpRequest;
      function setAuthorizationHeaderIfRequired(requestConfig) {
        return __awaiter(this, void 0, void 0, function() {
          var accessToken, refreshToken;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                if (requestConfig.headers === void 0) {
                  requestConfig.headers = {};
                }
                (0, logger_1.logDebugMessage)("setAuthorizationHeaderIfRequired: adding existing tokens as header");
                return [4, (0, fetch_1.getTokenForHeaderAuth)("access")];
              case 1:
                accessToken = _b.sent();
                return [4, (0, fetch_1.getTokenForHeaderAuth)("refresh")];
              case 2:
                refreshToken = _b.sent();
                if (accessToken !== void 0 && refreshToken !== void 0) {
                  if (requestConfig.headers["Authorization"] !== void 0 || requestConfig.headers["authorization"] !== void 0) {
                    (0, logger_1.logDebugMessage)(
                      "setAuthorizationHeaderIfRequired: Authorization header defined by the user, not adding"
                    );
                  } else {
                    (0, logger_1.logDebugMessage)(
                      "setAuthorizationHeaderIfRequired: added authorization header"
                    );
                    requestConfig.headers = __assign(__assign({}, requestConfig.headers), {
                      Authorization: "Bearer ".concat(accessToken)
                    });
                    requestConfig.__supertokensAddedAuthHeader = true;
                  }
                } else {
                  (0, logger_1.logDebugMessage)(
                    "setAuthorizationHeaderIfRequired: token for header based auth not found"
                  );
                }
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      function saveTokensFromHeaders(response) {
        return __awaiter(this, void 0, void 0, function() {
          var refreshToken, accessToken, frontToken, responseHeaders_1, antiCsrfToken, tok;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Saving updated tokens from the response");
                refreshToken = response.headers["st-refresh-token"];
                if (!(refreshToken !== void 0)) return [3, 2];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: saving new refresh token");
                return [4, (0, fetch_1.setToken)("refresh", refreshToken)];
              case 1:
                _b.sent();
                _b.label = 2;
              case 2:
                accessToken = response.headers["st-access-token"];
                if (!(accessToken !== void 0)) return [3, 4];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: saving new access token");
                return [4, (0, fetch_1.setToken)("access", accessToken)];
              case 3:
                _b.sent();
                _b.label = 4;
              case 4:
                frontToken = response.headers["front-token"];
                if (!(frontToken !== void 0)) return [3, 6];
                (0, logger_1.logDebugMessage)("doRequest: Setting sFrontToken: " + frontToken);
                return [4, fetch_1.FrontToken.setItem(frontToken)];
              case 5:
                _b.sent();
                responseHeaders_1 = new Headers();
                Object.entries(response.headers).forEach(function(_b2) {
                  var key = _b2[0], value = _b2[1];
                  Array.isArray(value) ? value.forEach(function(item) {
                    return responseHeaders_1.append(key, item);
                  }) : responseHeaders_1.append(key, value);
                });
                (0, fetch_1.updateClockSkewUsingFrontToken)({ frontToken, responseHeaders: responseHeaders_1 });
                _b.label = 6;
              case 6:
                antiCsrfToken = response.headers["anti-csrf"];
                if (!(antiCsrfToken !== void 0)) return [3, 9];
                return [4, (0, fetch_1.getLocalSessionState)(false)];
              case 7:
                tok = _b.sent();
                if (!(tok.status === "EXISTS")) return [3, 9];
                (0, logger_1.logDebugMessage)("doRequest: Setting anti-csrf token");
                return [4, fetch_1.AntiCsrfToken.setItem(tok.lastAccessTokenUpdate, antiCsrfToken)];
              case 8:
                _b.sent();
                _b.label = 9;
              case 9:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      function removeAuthHeaderIfMatchesLocalToken(config) {
        return __awaiter(this, void 0, void 0, function() {
          var accessToken, refreshToken, authHeader, res;
          return __generator(this, function(_b) {
            switch (_b.label) {
              case 0:
                return [4, (0, fetch_1.getTokenForHeaderAuth)("access")];
              case 1:
                accessToken = _b.sent();
                return [4, (0, fetch_1.getTokenForHeaderAuth)("refresh")];
              case 2:
                refreshToken = _b.sent();
                authHeader = config.headers.Authorization || config.headers.authorization;
                if (accessToken !== void 0 && refreshToken !== void 0) {
                  if (authHeader === "Bearer ".concat(accessToken) || "__supertokensAddedAuthHeader" in config) {
                    (0, logger_1.logDebugMessage)(
                      "removeAuthHeaderIfMatchesLocalToken: Removing Authorization from user provided headers because it contains our access token"
                    );
                    res = __assign(__assign({}, config), { headers: __assign({}, config.headers) });
                    delete res.headers.authorization;
                    delete res.headers.Authorization;
                    return [2, res];
                  }
                }
                return [2, config];
            }
          });
        });
      }
    }
  });

  // node_modules/supertokens-website/lib/build/error.js
  var require_error = __commonJS({
    "node_modules/supertokens-website/lib/build/error.js"(exports) {
      "use strict";
      var __extends = exports && exports.__extends || /* @__PURE__ */ (function() {
        var extendStatics = function(d, b) {
          extendStatics = Object.setPrototypeOf || { __proto__: [] } instanceof Array && function(d2, b2) {
            d2.__proto__ = b2;
          } || function(d2, b2) {
            for (var p in b2) if (Object.prototype.hasOwnProperty.call(b2, p)) d2[p] = b2[p];
          };
          return extendStatics(d, b);
        };
        return function(d, b) {
          if (typeof b !== "function" && b !== null)
            throw new TypeError("Class extends value " + String(b) + " is not a constructor or null");
          extendStatics(d, b);
          function __() {
            this.constructor = d;
          }
          d.prototype = b === null ? Object.create(b) : (__.prototype = b.prototype, new __());
        };
      })();
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.STGeneralError = void 0;
      var STGeneralError = (
        /** @class */
        (function(_super) {
          __extends(STGeneralError2, _super);
          function STGeneralError2(message) {
            var _this = _super.call(this, message) || this;
            _this.isSuperTokensGeneralError = true;
            return _this;
          }
          STGeneralError2.isThisError = function(err) {
            return err.isSuperTokensGeneralError === true;
          };
          return STGeneralError2;
        })(Error)
      );
      exports.STGeneralError = STGeneralError;
    }
  });

  // node_modules/supertokens-website/lib/build/xmlhttprequest.js
  var require_xmlhttprequest = __commonJS({
    "node_modules/supertokens-website/lib/build/xmlhttprequest.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.addInterceptorsToXMLHttpRequest = void 0;
      var fetch_1 = require_fetch();
      var logger_1 = require_logger();
      var windowHandler_1 = require_windowHandler();
      var processState_1 = require_processState();
      var XHR_EVENTS = ["readystatechange", "abort", "error", "load", "loadend", "loadstart", "progress", "timeout"];
      function addInterceptorsToXMLHttpRequest() {
        var firstEventLoopDone = new Promise(function(res) {
          return setTimeout(res, 0);
        });
        var oldXMLHttpRequest = XMLHttpRequest;
        (0, logger_1.logDebugMessage)("addInterceptorsToXMLHttpRequest called");
        XMLHttpRequest = function() {
          var actual = new oldXMLHttpRequest();
          var self = this;
          var listOfFunctionCallsInProxy = [];
          var requestHeaders = [];
          var customGetterValues = {};
          var customResponseHeaders;
          var eventHandlers = /* @__PURE__ */ new Map();
          var delayedQueue = firstEventLoopDone;
          function delayIfNecessary(cb) {
            delayedQueue = delayedQueue.finally(function() {
              var _a2;
              return (_a2 = cb()) === null || _a2 === void 0 ? void 0 : _a2.catch(function(err) {
                var ev = new ProgressEvent("error");
                ev.error = err;
                if (self.onerror !== void 0 && self.onerror !== null) {
                  self.onerror(ev);
                }
                redispatchEvent("error", ev);
              });
            });
          }
          var url = "";
          var doNotDoInterception = false;
          var preRequestLSS = void 0;
          var body;
          var sessionRefreshAttempts = 0;
          self.onload = null;
          self.onreadystatechange = null;
          self.onloadend = null;
          self.addEventListener = function(type, listener, _options) {
            var handlers = eventHandlers.get(type);
            if (handlers === void 0) {
              handlers = /* @__PURE__ */ new Set();
              eventHandlers.set(type, handlers);
            }
            handlers.add(listener);
          };
          self.removeEventListener = function(type, listener) {
            var handlers = eventHandlers.get(type);
            if (handlers === void 0) {
              handlers = /* @__PURE__ */ new Set();
              eventHandlers.set(type, handlers);
            }
            handlers.delete(listener);
          };
          function redispatchEvent(name, ev) {
            var handlers = eventHandlers.get(name);
            (0, logger_1.logDebugMessage)(
              "XHRInterceptor dispatching ".concat(ev.type, " to ").concat(handlers ? handlers.size : 0, " listeners")
            );
            if (handlers) {
              Array.from(handlers).forEach(function(handler) {
                return handler.apply(self, [ev]);
              });
            }
          }
          function handleRetryPostRefreshing() {
            return __awaiter(this, void 0, void 0, function() {
              var errorMessage, refreshResult, retryXhr;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    if (preRequestLSS === void 0) {
                      throw new Error("Should never come here..");
                    }
                    (0, logger_1.logDebugMessage)("XHRInterceptor.handleRetryPostRefreshing: preRequestLSS " + preRequestLSS.status);
                    if (sessionRefreshAttempts >= fetch_1.default.config.maxRetryAttemptsForSessionRefresh) {
                      (0, logger_1.logDebugMessage)(
                        "XHRInterceptor.handleRetryPostRefreshing: Maximum session refresh attempts reached. sessionRefreshAttempts: ".concat(sessionRefreshAttempts, ", maxRetryAttemptsForSessionRefresh: ").concat(fetch_1.default.config.maxRetryAttemptsForSessionRefresh)
                      );
                      customGetterValues["status"] = 0;
                      customGetterValues["statusText"] = "";
                      customGetterValues["responseType"] = "";
                      errorMessage = "Received a 401 response from ".concat(
                        url,
                        ". Attempted to refresh the session and retry the request with the updated session tokens "
                      ).concat(
                        fetch_1.default.config.maxRetryAttemptsForSessionRefresh,
                        " times, but each attempt resulted in a 401 error. The maximum session refresh limit has been reached. Please investigate your API. To increase the session refresh attempts, update maxRetryAttemptsForSessionRefresh in the config."
                      );
                      console.error(errorMessage);
                      throw new Error(errorMessage);
                    }
                    return [4, (0, fetch_1.onUnauthorisedResponse)(preRequestLSS)];
                  case 1:
                    refreshResult = _a2.sent();
                    sessionRefreshAttempts++;
                    (0, logger_1.logDebugMessage)("XHRInterceptor.handleRetryPostRefreshing: sessionRefreshAttempts: " + sessionRefreshAttempts);
                    if (refreshResult.result !== "RETRY") {
                      (0, logger_1.logDebugMessage)(
                        "XHRInterceptor.handleRetryPostRefreshing: Not retrying original request " + !!refreshResult.error
                      );
                      if (refreshResult.error !== void 0) {
                        throw refreshResult.error;
                      }
                      return [2, true];
                    }
                    (0, logger_1.logDebugMessage)("XHRInterceptor.handleRetryPostRefreshing: Retrying original request");
                    retryXhr = new oldXMLHttpRequest();
                    setUpXHR(self, retryXhr, true);
                    listOfFunctionCallsInProxy.forEach(function(i) {
                      i(retryXhr);
                    });
                    sendXHR(retryXhr, body);
                    return [2, false];
                }
              });
            });
          }
          function handleResponse(xhr) {
            return __awaiter(this, void 0, void 0, function() {
              var status_1, headers, err_1, resp, ev;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    if (doNotDoInterception) {
                      (0, logger_1.logDebugMessage)(
                        "XHRInterceptor.handleResponse: Returning without interception"
                      );
                      return [2, true];
                    }
                    _a2.label = 1;
                  case 1:
                    _a2.trys.push([1, 7, , 11]);
                    (0, logger_1.logDebugMessage)("XHRInterceptor.handleResponse: Interception started");
                    processState_1.ProcessState.getInstance().addState(
                      processState_1.PROCESS_STATE.CALLING_INTERCEPTION_RESPONSE
                    );
                    status_1 = xhr.status;
                    headers = getResponseHeadersFromXHR(xhr);
                    return [4, saveTokensFromHeaders(headers)];
                  case 2:
                    _a2.sent();
                    (0, fetch_1.fireSessionUpdateEventsIfNecessary)(preRequestLSS.status === "EXISTS", status_1, headers.get("front-token"));
                    if (!(status_1 === fetch_1.default.config.sessionExpiredStatusCode))
                      return [3, 4];
                    (0, logger_1.logDebugMessage)("responseInterceptor: Status code is: " + status_1);
                    return [4, handleRetryPostRefreshing()];
                  case 3:
                    return [2, _a2.sent()];
                  case 4:
                    if (!(status_1 === fetch_1.default.config.invalidClaimStatusCode)) return [3, 6];
                    return [4, (0, fetch_1.onInvalidClaimResponse)({ data: xhr.responseText })];
                  case 5:
                    _a2.sent();
                    _a2.label = 6;
                  case 6:
                    return [2, true];
                  case 7:
                    err_1 = _a2.sent();
                    (0, logger_1.logDebugMessage)("XHRInterceptor.handleResponse: caught error");
                    if (!(err_1.status !== void 0)) return [3, 9];
                    return [4, getXMLHttpStatusAndResponseTextFromFetchResponse(err_1)];
                  case 8:
                    resp = _a2.sent();
                    customGetterValues["status"] = resp.status;
                    customGetterValues["statusText"] = resp.statusText;
                    customGetterValues["responseType"] = resp.responseType;
                    customResponseHeaders = resp.headers;
                    if (resp.responseType === "json") {
                      try {
                        customGetterValues["response"] = JSON.parse(resp.responseText);
                      } catch (_b) {
                        customGetterValues["response"] = resp.responseText;
                      }
                    } else {
                      customGetterValues["response"] = resp.responseText;
                    }
                    customGetterValues["responseText"] = resp.responseText;
                    return [3, 10];
                  case 9:
                    ev = new ProgressEvent("error");
                    ev.error = err_1;
                    if (self.onerror !== void 0 && self.onerror !== null) {
                      self.onerror(ev);
                    }
                    redispatchEvent("error", ev);
                    _a2.label = 10;
                  case 10:
                    return [2, true];
                  case 11:
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          }
          self.open = function(_, u) {
            (0, logger_1.logDebugMessage)("XHRInterceptor.open called");
            var args = arguments;
            url = u;
            try {
              doNotDoInterception = typeof url === "string" && !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                url,
                fetch_1.default.config.apiDomain,
                fetch_1.default.config.sessionTokenBackendDomain
              ) || typeof url !== "string" && !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                url.toString(),
                fetch_1.default.config.apiDomain,
                fetch_1.default.config.sessionTokenBackendDomain
              );
            } catch (err) {
              if (err.message === "Please provide a valid domain name") {
                (0, logger_1.logDebugMessage)(
                  "XHRInterceptor.open: Trying shouldDoInterceptionBasedOnUrl with location.origin"
                );
                doNotDoInterception = !fetch_1.default.recipeImpl.shouldDoInterceptionBasedOnUrl(
                  windowHandler_1.default.getReferenceOrThrow().windowHandler.location.getOrigin(),
                  fetch_1.default.config.apiDomain,
                  fetch_1.default.config.sessionTokenBackendDomain
                );
              } else {
                throw err;
              }
            }
            delayIfNecessary(function() {
              listOfFunctionCallsInProxy.push(function(xhr) {
                xhr.open.apply(xhr, args);
              });
              actual.open.apply(actual, args);
            });
          };
          self.send = function(inputBody) {
            body = inputBody;
            sendXHR(actual, body);
          };
          self.setRequestHeader = function(name, value) {
            var _this = this;
            (0, logger_1.logDebugMessage)("XHRInterceptor.setRequestHeader: Called with ".concat(name));
            if (doNotDoInterception) {
              delayIfNecessary(function() {
                return actual.setRequestHeader(name, value);
              });
              return;
            }
            if (name === "anti-csrf") {
              return;
            }
            delayIfNecessary(function() {
              return __awaiter(_this, void 0, void 0, function() {
                var accessToken, refreshToken;
                return __generator(this, function(_a2) {
                  switch (_a2.label) {
                    case 0:
                      if (!(name.toLowerCase() === "authorization")) return [3, 3];
                      (0, logger_1.logDebugMessage)("XHRInterceptor.setRequestHeader: checking if user provided auth header matches local token");
                      return [4, (0, fetch_1.getTokenForHeaderAuth)("access")];
                    case 1:
                      accessToken = _a2.sent();
                      return [4, (0, fetch_1.getTokenForHeaderAuth)("refresh")];
                    case 2:
                      refreshToken = _a2.sent();
                      if (accessToken !== void 0 && refreshToken !== void 0 && value === "Bearer ".concat(accessToken)) {
                        (0, logger_1.logDebugMessage)(
                          "XHRInterceptor.setRequestHeader: skipping Authorization from user provided headers because it contains our access token"
                        );
                        return [
                          2
                          /*return*/
                        ];
                      }
                      _a2.label = 3;
                    case 3:
                      listOfFunctionCallsInProxy.push(function(xhr) {
                        xhr.setRequestHeader(name, value);
                      });
                      requestHeaders.push({ name, value });
                      actual.setRequestHeader(name, value);
                      return [
                        2
                        /*return*/
                      ];
                  }
                });
              });
            });
          };
          var copiedProps = void 0;
          setUpXHR(self, actual, false);
          function setUpXHR(self2, xhr, isRetry) {
            var responseProcessed;
            var delayedEvents = ["load", "loadend", "readystatechange"];
            (0, logger_1.logDebugMessage)("XHRInterceptor.setUpXHR called");
            var _loop_1 = function(name_12) {
              (0, logger_1.logDebugMessage)("XHRInterceptor added listener for event ".concat(name_12));
              xhr.addEventListener(name_12, function(ev) {
                (0, logger_1.logDebugMessage)("XHRInterceptor got event ".concat(name_12));
                if (!delayedEvents.includes(name_12)) {
                  redispatchEvent(name_12, ev);
                }
              });
            };
            for (var _i = 0, XHR_EVENTS_1 = XHR_EVENTS; _i < XHR_EVENTS_1.length; _i++) {
              var name_1 = XHR_EVENTS_1[_i];
              _loop_1(name_1);
            }
            xhr.onload = function(ev) {
              if (responseProcessed === void 0) {
                responseProcessed = handleResponse(xhr);
              }
              responseProcessed.then(function(callself) {
                if (!callself) {
                  return;
                }
                if (self2.onload) {
                  self2.onload(ev);
                }
                redispatchEvent("load", ev);
              });
            };
            xhr.onreadystatechange = function(ev) {
              if (xhr.readyState === oldXMLHttpRequest.DONE) {
                if (responseProcessed === void 0) {
                  responseProcessed = handleResponse(xhr);
                }
                responseProcessed.then(function(callself) {
                  if (!callself) {
                    return;
                  }
                  if (self2.onreadystatechange) self2.onreadystatechange(ev);
                  redispatchEvent("readystatechange", ev);
                });
              } else {
                if (self2.onreadystatechange) {
                  self2.onreadystatechange(ev);
                }
                redispatchEvent("readystatechange", ev);
              }
            };
            xhr.onloadend = function(ev) {
              if (responseProcessed === void 0) {
                responseProcessed = handleResponse(xhr);
              }
              responseProcessed.then(function(callself) {
                if (!callself) {
                  return;
                }
                if (self2.onloadend) {
                  self2.onloadend(ev);
                }
                redispatchEvent("loadend", ev);
              });
            };
            self2.getAllResponseHeaders = function() {
              var headersString;
              if (customResponseHeaders) {
                headersString = "";
                customResponseHeaders.forEach(function(v, k) {
                  return headersString += "".concat(k, ": ").concat(v, "\r\n");
                });
              } else {
                headersString = xhr.getAllResponseHeaders();
              }
              return headersString + "x-supertokens-xhr-intercepted: true\r\n";
            };
            self2.getResponseHeader = function(name) {
              if (name === "x-supertokens-xhr-intercepted") {
                return "true";
              }
              if (customResponseHeaders) {
                return customResponseHeaders.get(name);
              }
              return xhr.getResponseHeader(name);
            };
            if (copiedProps === void 0) {
              copiedProps = [];
              for (var prop in xhr) {
                if (!(prop in self2)) {
                  copiedProps.push(prop);
                }
              }
            }
            var _loop_2 = function(prop2) {
              if (typeof xhr[prop2] === "function") {
                Object.defineProperty(self2, prop2, {
                  configurable: true,
                  value: function() {
                    var args = arguments;
                    if (!isRetry) {
                      listOfFunctionCallsInProxy.push(function(xhr2) {
                        xhr2[prop2].apply(xhr2, args);
                      });
                    }
                    return xhr[prop2].apply(xhr, args);
                  }
                });
              } else {
                Object.defineProperty(self2, prop2, {
                  configurable: true,
                  get: function() {
                    if (customGetterValues[prop2] !== void 0) {
                      return customGetterValues[prop2];
                    }
                    return xhr[prop2];
                  },
                  set: function(val) {
                    if (!isRetry) {
                      listOfFunctionCallsInProxy.push(function(xhr2) {
                        xhr2[prop2] = val;
                      });
                    }
                    (0, logger_1.logDebugMessage)("XHRInterceptor.set[".concat(prop2, "] = ").concat(val));
                    xhr[prop2] = val;
                  }
                });
              }
            };
            for (var _a2 = 0, copiedProps_1 = copiedProps; _a2 < copiedProps_1.length; _a2++) {
              var prop = copiedProps_1[_a2];
              _loop_2(prop);
            }
          }
          function sendXHR(xhr, body2) {
            var _this = this;
            (0, logger_1.logDebugMessage)("XHRInterceptor.send: called");
            (0, logger_1.logDebugMessage)("XHRInterceptor.send: Value of doNotDoInterception: " + doNotDoInterception);
            if (doNotDoInterception) {
              (0, logger_1.logDebugMessage)("XHRInterceptor.send: Returning without interception");
              delayIfNecessary(function() {
                return xhr.send(body2);
              });
              return;
            }
            (0, logger_1.logDebugMessage)("XHRInterceptor.send: Interception started");
            processState_1.ProcessState.getInstance().addState(
              processState_1.PROCESS_STATE.CALLING_INTERCEPTION_REQUEST
            );
            delayIfNecessary(function() {
              return __awaiter(_this, void 0, void 0, function() {
                var antiCsrfToken, transferMethod;
                return __generator(this, function(_a2) {
                  switch (_a2.label) {
                    case 0:
                      return [4, (0, fetch_1.getLocalSessionState)(true)];
                    case 1:
                      preRequestLSS = _a2.sent();
                      if (!(preRequestLSS.status === "EXISTS")) return [3, 3];
                      return [
                        4,
                        fetch_1.AntiCsrfToken.getToken(preRequestLSS.lastAccessTokenUpdate)
                      ];
                    case 2:
                      antiCsrfToken = _a2.sent();
                      if (antiCsrfToken !== void 0) {
                        (0, logger_1.logDebugMessage)(
                          "XHRInterceptor.send: Adding anti-csrf token to request"
                        );
                        xhr.setRequestHeader("anti-csrf", antiCsrfToken);
                      }
                      _a2.label = 3;
                    case 3:
                      if (fetch_1.default.config.autoAddCredentials) {
                        (0, logger_1.logDebugMessage)("XHRInterceptor.send: Adding credentials include");
                        self.withCredentials = true;
                      }
                      if (!requestHeaders.some(function(i) {
                        return i.name === "rid";
                      })) {
                        (0, logger_1.logDebugMessage)("XHRInterceptor.send: Adding rid header: anti-csrf");
                        xhr.setRequestHeader("rid", "anti-csrf");
                      } else {
                        (0, logger_1.logDebugMessage)(
                          "XHRInterceptor.send: rid header was already there in request"
                        );
                      }
                      transferMethod = fetch_1.default.config.tokenTransferMethod;
                      if (!requestHeaders.some(function(i) {
                        return i.name === "st-auth-mode";
                      })) {
                        (0, logger_1.logDebugMessage)(
                          "XHRInterceptor.send: Adding st-auth-mode header: " + transferMethod
                        );
                        xhr.setRequestHeader("st-auth-mode", transferMethod);
                      } else {
                        (0, logger_1.logDebugMessage)(
                          "XHRInterceptor.send: st-auth-mode header was already there in request"
                        );
                      }
                      return [4, setAuthorizationHeaderIfRequired(xhr, requestHeaders)];
                    case 4:
                      _a2.sent();
                      (0, logger_1.logDebugMessage)("XHRInterceptor.send: Making user's http call");
                      return [2, xhr.send(body2)];
                  }
                });
              });
            });
          }
        };
        XMLHttpRequest.__interceptedBySuperTokens = true;
        XMLHttpRequest.__original = oldXMLHttpRequest;
      }
      exports.addInterceptorsToXMLHttpRequest = addInterceptorsToXMLHttpRequest;
      function getXMLHttpStatusAndResponseTextFromFetchResponse(response) {
        return __awaiter(this, void 0, void 0, function() {
          var contentType, data, responseType, _a2, _b, _c;
          return __generator(this, function(_d) {
            switch (_d.label) {
              case 0:
                contentType = response.headers.get("content-type");
                data = "";
                responseType = "text";
                if (!(contentType === null)) return [3, 5];
                _d.label = 1;
              case 1:
                _d.trys.push([1, 3, , 4]);
                return [4, response.text()];
              case 2:
                data = _d.sent();
                return [3, 4];
              case 3:
                _a2 = _d.sent();
                data = "";
                return [3, 4];
              case 4:
                return [3, 9];
              case 5:
                if (!contentType.includes("application/json")) return [3, 7];
                responseType = "json";
                _c = (_b = JSON).stringify;
                return [4, response.json()];
              case 6:
                data = _c.apply(_b, [_d.sent()]);
                return [3, 9];
              case 7:
                if (!contentType.includes("text/")) return [3, 9];
                return [4, response.text()];
              case 8:
                data = _d.sent();
                _d.label = 9;
              case 9:
                return [
                  2,
                  {
                    status: response.status,
                    responseText: data,
                    statusText: response.statusText,
                    responseType,
                    headers: response.headers
                  }
                ];
            }
          });
        });
      }
      function setAuthorizationHeaderIfRequired(xhr, requestHeaders) {
        return __awaiter(this, void 0, void 0, function() {
          var accessToken, refreshToken;
          return __generator(this, function(_a2) {
            switch (_a2.label) {
              case 0:
                (0, logger_1.logDebugMessage)("setAuthorizationHeaderIfRequired: adding existing tokens as header");
                return [4, (0, fetch_1.getTokenForHeaderAuth)("access")];
              case 1:
                accessToken = _a2.sent();
                return [4, (0, fetch_1.getTokenForHeaderAuth)("refresh")];
              case 2:
                refreshToken = _a2.sent();
                if (accessToken !== void 0 && refreshToken !== void 0) {
                  if (requestHeaders.some(function(_a3) {
                    var name = _a3.name;
                    return name.toLowerCase() === "authorization";
                  })) {
                    (0, logger_1.logDebugMessage)(
                      "setAuthorizationHeaderIfRequired: Authorization header defined by the user, not adding"
                    );
                  } else {
                    if (accessToken !== void 0) {
                      (0, logger_1.logDebugMessage)(
                        "setAuthorizationHeaderIfRequired: added authorization header"
                      );
                      xhr.setRequestHeader("Authorization", "Bearer ".concat(accessToken));
                    }
                  }
                } else {
                  (0, logger_1.logDebugMessage)(
                    "setAuthorizationHeaderIfRequired: token for header based auth not found"
                  );
                }
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      function saveTokensFromHeaders(headers) {
        return __awaiter(this, void 0, void 0, function() {
          var refreshToken, accessToken, frontToken, antiCsrfToken, tok;
          return __generator(this, function(_a2) {
            switch (_a2.label) {
              case 0:
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Saving updated tokens from the response");
                refreshToken = headers.get("st-refresh-token");
                if (!(refreshToken !== null)) return [3, 2];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: saving new refresh token");
                return [4, (0, fetch_1.setToken)("refresh", refreshToken)];
              case 1:
                _a2.sent();
                _a2.label = 2;
              case 2:
                accessToken = headers.get("st-access-token");
                if (!(accessToken !== null)) return [3, 4];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: saving new access token");
                return [4, (0, fetch_1.setToken)("access", accessToken)];
              case 3:
                _a2.sent();
                _a2.label = 4;
              case 4:
                frontToken = headers.get("front-token");
                if (!(frontToken !== null)) return [3, 6];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Setting sFrontToken: " + frontToken);
                return [4, fetch_1.FrontToken.setItem(frontToken)];
              case 5:
                _a2.sent();
                (0, fetch_1.updateClockSkewUsingFrontToken)({ frontToken, responseHeaders: headers });
                _a2.label = 6;
              case 6:
                antiCsrfToken = headers.get("anti-csrf");
                if (!(antiCsrfToken !== null)) return [3, 9];
                return [4, (0, fetch_1.getLocalSessionState)(false)];
              case 7:
                tok = _a2.sent();
                if (!(tok.status === "EXISTS")) return [3, 9];
                (0, logger_1.logDebugMessage)("saveTokensFromHeaders: Setting anti-csrf token");
                return [4, fetch_1.AntiCsrfToken.setItem(tok.lastAccessTokenUpdate, antiCsrfToken)];
              case 8:
                _a2.sent();
                _a2.label = 9;
              case 9:
                return [
                  2
                  /*return*/
                ];
            }
          });
        });
      }
      function getResponseHeadersFromXHR(xhr) {
        return new Headers(
          xhr.getAllResponseHeaders().split("\r\n").map(function(line) {
            var sep = line.indexOf(": ");
            if (sep === -1) {
              return ["", ""];
            }
            return [line.slice(0, sep), line.slice(sep + 2)];
          }).filter(function(e) {
            return e[0].length !== 0;
          })
        );
      }
    }
  });

  // node_modules/supertokens-website/lib/build/recipeImplementation.js
  var require_recipeImplementation = __commonJS({
    "node_modules/supertokens-website/lib/build/recipeImplementation.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      var fetch_1 = require_fetch();
      var axios_1 = require_axios();
      var version_1 = require_version();
      var logger_1 = require_logger();
      var error_1 = require_error();
      var xmlhttprequest_1 = require_xmlhttprequest();
      var utils_1 = require_utils();
      var dateProvider_1 = require_dateProvider();
      var lockFactory_1 = require_lockFactory();
      var MAX_REFRESH_LOCK_TRY_COUNT = 100;
      var CLAIM_REFRESH_LOCK_NAME = "CLAIM_REFRESH_LOCK";
      function RecipeImplementation(recipeImplInput) {
        return {
          addXMLHttpRequestInterceptor: function(_) {
            (0, logger_1.logDebugMessage)("addXMLHttpRequestInterceptorAndReturnModified: called");
            (0, xmlhttprequest_1.addInterceptorsToXMLHttpRequest)();
          },
          addFetchInterceptorsAndReturnModifiedFetch: function(input) {
            (0, logger_1.logDebugMessage)("addFetchInterceptorsAndReturnModifiedFetch: called");
            return function(url, config) {
              return __awaiter(this, void 0, void 0, function() {
                return __generator(this, function(_a2) {
                  switch (_a2.label) {
                    case 0:
                      return [
                        4,
                        fetch_1.default.doRequest(
                          function(config2) {
                            return input.originalFetch(
                              typeof url === "object" && "clone" in url ? url.clone() : url,
                              __assign({}, config2)
                            );
                          },
                          config,
                          url
                        )
                      ];
                    case 1:
                      return [2, _a2.sent()];
                  }
                });
              });
            };
          },
          addAxiosInterceptors: function(input) {
            (0, logger_1.logDebugMessage)("addAxiosInterceptors: called");
            if (XMLHttpRequest.__interceptedBySuperTokens) {
              console.warn(
                "Not adding axios interceptor since XMLHttpRequest is already added. This is just a warning."
              );
              console.warn("Our axios and XMLHttpRequest interceptors cannot be used at the same time.");
              console.warn(
                "Since XMLHttpRequest is added automatically and supports axios by default, you can just remove addAxiosInterceptors from your code."
              );
              console.warn(
                "If you want to continue using our axios interceptor, you can override addXMLHttpRequestInterceptor with an empty function."
              );
              (0, logger_1.logDebugMessage)(
                "addAxiosInterceptors: not adding, because XHR interceptors are already in place"
              );
              return;
            }
            var requestInterceptors = input.axiosInstance.interceptors.request;
            for (var i = 0; i < requestInterceptors.handlers.length; i++) {
              if (requestInterceptors.handlers[i].fulfilled === axios_1.interceptorFunctionRequestFulfilled) {
                (0, logger_1.logDebugMessage)(
                  "addAxiosInterceptors: not adding because already added on this instance"
                );
                return;
              }
            }
            input.axiosInstance.interceptors.request.use(axios_1.interceptorFunctionRequestFulfilled, function(error) {
              return __awaiter(this, void 0, void 0, function() {
                return __generator(this, function(_a2) {
                  throw error;
                });
              });
            });
            input.axiosInstance.interceptors.response.use(
              (0, axios_1.responseInterceptor)(input.axiosInstance),
              (0, axios_1.responseErrorInterceptor)(input.axiosInstance)
            );
          },
          getUserId: function(_) {
            return __awaiter(this, void 0, void 0, function() {
              var tokenInfo;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("getUserId: called");
                    return [4, fetch_1.FrontToken.getTokenInfo()];
                  case 1:
                    tokenInfo = _a2.sent();
                    if (tokenInfo === void 0) {
                      throw new Error("No session exists");
                    }
                    (0, logger_1.logDebugMessage)("getUserId: returning: " + tokenInfo.uid);
                    return [2, tokenInfo.uid];
                }
              });
            });
          },
          getAccessTokenPayloadSecurely: function(input) {
            return __awaiter(this, void 0, void 0, function() {
              var tokenInfo, retry;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("getAccessTokenPayloadSecurely: called");
                    return [4, fetch_1.FrontToken.getTokenInfo()];
                  case 1:
                    tokenInfo = _a2.sent();
                    if (tokenInfo === void 0) {
                      throw new Error("No session exists");
                    }
                    if (!(tokenInfo.ate < dateProvider_1.default.getReferenceOrThrow().dateProvider.now()))
                      return [3, 5];
                    (0, logger_1.logDebugMessage)("getAccessTokenPayloadSecurely: access token expired. Refreshing session");
                    return [4, fetch_1.default.attemptRefreshingSession()];
                  case 2:
                    retry = _a2.sent();
                    if (!retry) return [3, 4];
                    return [
                      4,
                      this.getAccessTokenPayloadSecurely({
                        userContext: input.userContext
                      })
                    ];
                  case 3:
                    return [2, _a2.sent()];
                  case 4:
                    throw new Error("Could not refresh session");
                  case 5:
                    (0, logger_1.logDebugMessage)("getAccessTokenPayloadSecurely: returning: " + JSON.stringify(tokenInfo.up));
                    return [2, tokenInfo.up];
                }
              });
            });
          },
          doesSessionExist: function(_) {
            return __awaiter(this, void 0, void 0, function() {
              var tokenInfo, preRequestLSS, refresh;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("doesSessionExist: called");
                    return [4, fetch_1.FrontToken.getTokenInfo()];
                  case 1:
                    tokenInfo = _a2.sent();
                    if (tokenInfo === void 0) {
                      (0, logger_1.logDebugMessage)("doesSessionExist: access token does not exist locally");
                      return [2, false];
                    }
                    if (!(tokenInfo.ate < dateProvider_1.default.getReferenceOrThrow().dateProvider.now()))
                      return [3, 4];
                    (0, logger_1.logDebugMessage)("doesSessionExist: access token expired. Refreshing session");
                    return [4, (0, fetch_1.getLocalSessionState)(false)];
                  case 2:
                    preRequestLSS = _a2.sent();
                    return [4, (0, fetch_1.onUnauthorisedResponse)(preRequestLSS)];
                  case 3:
                    refresh = _a2.sent();
                    return [2, refresh.result === "RETRY"];
                  case 4:
                    return [2, true];
                }
              });
            });
          },
          signOut: function(input) {
            return __awaiter(this, void 0, void 0, function() {
              var preAPIResult, resp, responseJson, message;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    (0, logger_1.logDebugMessage)("signOut: called");
                    return [4, this.doesSessionExist(input)];
                  case 1:
                    if (!_a2.sent()) {
                      (0, logger_1.logDebugMessage)("signOut: exiting early because session does not exist");
                      (0, logger_1.logDebugMessage)("signOut: firing SIGN_OUT event");
                      recipeImplInput.onHandleEvent({
                        action: "SIGN_OUT",
                        userContext: input.userContext
                      });
                      return [
                        2
                        /*return*/
                      ];
                    }
                    (0, logger_1.logDebugMessage)("signOut: Calling refresh pre API hook");
                    return [
                      4,
                      recipeImplInput.preAPIHook({
                        action: "SIGN_OUT",
                        requestInit: {
                          method: "post",
                          headers: {
                            "fdi-version": version_1.supported_fdi.join(","),
                            rid: fetch_1.default.rid
                          }
                        },
                        url: fetch_1.default.signOutUrl,
                        userContext: input.userContext
                      })
                    ];
                  case 2:
                    preAPIResult = _a2.sent();
                    (0, logger_1.logDebugMessage)("signOut: Calling API");
                    return [4, fetch(preAPIResult.url, preAPIResult.requestInit)];
                  case 3:
                    resp = _a2.sent();
                    (0, logger_1.logDebugMessage)("signOut: API ended");
                    (0, logger_1.logDebugMessage)("signOut: API responded with status code: " + resp.status);
                    if (resp.status === recipeImplInput.sessionExpiredStatusCode) {
                      return [
                        2
                        /*return*/
                      ];
                    }
                    if (resp.status >= 300) {
                      throw resp;
                    }
                    return [
                      4,
                      recipeImplInput.postAPIHook({
                        action: "SIGN_OUT",
                        requestInit: preAPIResult.requestInit,
                        url: preAPIResult.url,
                        fetchResponse: resp.clone(),
                        userContext: input.userContext
                      })
                    ];
                  case 4:
                    _a2.sent();
                    return [4, resp.clone().json()];
                  case 5:
                    responseJson = _a2.sent();
                    if (responseJson.status === "GENERAL_ERROR") {
                      (0, logger_1.logDebugMessage)("doRequest: Throwing general error");
                      message = responseJson.message === void 0 ? "No Error Message Provided" : responseJson.message;
                      throw new error_1.STGeneralError(message);
                    }
                    return [
                      2
                      /*return*/
                    ];
                }
              });
            });
          },
          getInvalidClaimsFromResponse: function(input) {
            return __awaiter(this, void 0, void 0, function() {
              var body;
              return __generator(this, function(_a2) {
                switch (_a2.label) {
                  case 0:
                    if (!("body" in input.response)) return [3, 2];
                    return [4, input.response.clone().json()];
                  case 1:
                    body = _a2.sent();
                    return [3, 3];
                  case 2:
                    if (typeof input.response.data === "string") {
                      body = JSON.parse(input.response.data);
                    } else {
                      body = input.response.data;
                    }
                    _a2.label = 3;
                  case 3:
                    return [2, body.claimValidationErrors];
                }
              });
            });
          },
          getGlobalClaimValidators: function(input) {
            return input.claimValidatorsAddedByOtherRecipes;
          },
          validateClaims: function(input) {
            return __awaiter(this, void 0, void 0, function() {
              var accessTokenPayload, tryCount, lockFactory, claimRefreshLock, _i, _a2, validator, err_1, errors, _b, _c, validator, validationRes;
              return __generator(this, function(_d) {
                switch (_d.label) {
                  case 0:
                    tryCount = 0;
                    _d.label = 1;
                  case 1:
                    if (!(++tryCount < MAX_REFRESH_LOCK_TRY_COUNT)) return [3, 20];
                    return [4, lockFactory_1.default.getReferenceOrThrow().lockFactory()];
                  case 2:
                    lockFactory = _d.sent();
                    (0, logger_1.logDebugMessage)("validateClaims: trying to acquire claim refresh lock");
                    return [4, lockFactory.acquireLock(CLAIM_REFRESH_LOCK_NAME)];
                  case 3:
                    claimRefreshLock = _d.sent();
                    if (!claimRefreshLock) return [3, 18];
                    _d.label = 4;
                  case 4:
                    _d.trys.push([4, , 15, 17]);
                    return [
                      4,
                      this.getAccessTokenPayloadSecurely({
                        userContext: input.userContext
                      })
                    ];
                  case 5:
                    accessTokenPayload = _d.sent();
                    (0, logger_1.logDebugMessage)("validateClaims: claim refresh lock acquired");
                    _i = 0, _a2 = input.claimValidators;
                    _d.label = 6;
                  case 6:
                    if (!(_i < _a2.length)) return [3, 14];
                    validator = _a2[_i];
                    return [4, validator.shouldRefresh(accessTokenPayload, input.userContext)];
                  case 7:
                    if (!_d.sent()) return [3, 13];
                    _d.label = 8;
                  case 8:
                    _d.trys.push([8, 10, , 11]);
                    return [4, validator.refresh(input.userContext)];
                  case 9:
                    _d.sent();
                    return [3, 11];
                  case 10:
                    err_1 = _d.sent();
                    console.error(
                      "Encountered an error while refreshing validator ".concat(validator.id),
                      err_1
                    );
                    return [3, 11];
                  case 11:
                    return [
                      4,
                      this.getAccessTokenPayloadSecurely({
                        userContext: input.userContext
                      })
                    ];
                  case 12:
                    accessTokenPayload = _d.sent();
                    _d.label = 13;
                  case 13:
                    _i++;
                    return [3, 6];
                  case 14:
                    return [3, 17];
                  case 15:
                    (0, logger_1.logDebugMessage)("validateClaims: releasing claim refresh lock");
                    return [4, lockFactory.releaseLock(CLAIM_REFRESH_LOCK_NAME)];
                  case 16:
                    _d.sent();
                    return [
                      7
                      /*endfinally*/
                    ];
                  case 17:
                    return [3, 20];
                  case 18:
                    (0, logger_1.logDebugMessage)("validateClaims: Retrying refresh lock ".concat(tryCount, "/").concat(MAX_REFRESH_LOCK_TRY_COUNT));
                    _d.label = 19;
                  case 19:
                    return [3, 1];
                  case 20:
                    if (!(tryCount === MAX_REFRESH_LOCK_TRY_COUNT)) return [3, 22];
                    (0, logger_1.logDebugMessage)("validateClaims: ran out of retries while trying to acquire claim refresh lock");
                    return [
                      4,
                      this.getAccessTokenPayloadSecurely({ userContext: input.userContext })
                    ];
                  case 21:
                    accessTokenPayload = _d.sent();
                    _d.label = 22;
                  case 22:
                    errors = [];
                    _b = 0, _c = input.claimValidators;
                    _d.label = 23;
                  case 23:
                    if (!(_b < _c.length)) return [3, 26];
                    validator = _c[_b];
                    return [4, validator.validate(accessTokenPayload, input.userContext)];
                  case 24:
                    validationRes = _d.sent();
                    if (!validationRes.isValid) {
                      errors.push({
                        id: validator.id,
                        reason: validationRes.reason
                      });
                    }
                    _d.label = 25;
                  case 25:
                    _b++;
                    return [3, 23];
                  case 26:
                    return [2, errors];
                }
              });
            });
          },
          shouldDoInterceptionBasedOnUrl: function(toCheckUrl, apiDomain, sessionTokenBackendDomain) {
            (0, logger_1.logDebugMessage)(
              "shouldDoInterceptionBasedOnUrl: toCheckUrl: " + toCheckUrl + " apiDomain: " + apiDomain + " sessionTokenBackendDomain: " + sessionTokenBackendDomain
            );
            if (toCheckUrl.includes("superTokensDoNotDoInterception")) {
              return false;
            }
            toCheckUrl = (0, utils_1.normaliseURLDomainOrThrowError)(toCheckUrl);
            var urlObj = new URL(toCheckUrl);
            var domain = urlObj.hostname;
            var apiDomainAndInputDomainMatch = false;
            if (apiDomain !== "") {
              apiDomain = (0, utils_1.normaliseURLDomainOrThrowError)(apiDomain);
              var apiUrlObj = new URL(apiDomain);
              apiDomainAndInputDomainMatch = domain === apiUrlObj.hostname;
            }
            if (sessionTokenBackendDomain === void 0 || apiDomainAndInputDomainMatch) {
              return apiDomainAndInputDomainMatch;
            } else {
              var normalisedsessionDomain = (0, utils_1.normaliseSessionScopeOrThrowError)(sessionTokenBackendDomain);
              return (0, utils_1.matchesDomainOrSubdomain)(domain, normalisedsessionDomain);
            }
          },
          calculateClockSkewInMillis: function(_a2) {
            var accessTokenPayload = _a2.accessTokenPayload;
            (0, logger_1.logDebugMessage)("calculateClockSkewInMillis: called");
            var tokenIssuedAt = accessTokenPayload === null || accessTokenPayload === void 0 ? void 0 : accessTokenPayload.iat;
            if (tokenIssuedAt === void 0 || typeof tokenIssuedAt !== "number") {
              (0, logger_1.logDebugMessage)(
                "calculateClockSkewInMillis: payload iat is undefined or not a number. This may happen due to an unsupported backend sdk. Returning 0"
              );
              return 0;
            }
            var estimatedServerTimeNow = tokenIssuedAt * 1e3;
            var clockSkewInMillis = estimatedServerTimeNow - Date.now();
            (0, logger_1.logDebugMessage)("calculateClockSkewInMillis: returning " + clockSkewInMillis);
            return clockSkewInMillis;
          }
        };
      }
      exports.default = RecipeImplementation;
    }
  });

  // node_modules/supertokens-js-override/lib/build/getProxyObject.js
  var require_getProxyObject = __commonJS({
    "node_modules/supertokens-js-override/lib/build/getProxyObject.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p))
              t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.getProxyObject = void 0;
      function getProxyObject(orig) {
        var ret = __assign(__assign({}, orig), { _call: function(_, __) {
          throw new Error("This function should only be called through the recipe object");
        } });
        var keys = Object.keys(ret);
        var _loop_1 = function(k2) {
          if (k2 !== "_call") {
            ret[k2] = function() {
              var args = [];
              for (var _i2 = 0; _i2 < arguments.length; _i2++) {
                args[_i2] = arguments[_i2];
              }
              return this._call(k2, args);
            };
          }
        };
        for (var _i = 0, keys_1 = keys; _i < keys_1.length; _i++) {
          var k = keys_1[_i];
          _loop_1(k);
        }
        return ret;
      }
      exports.getProxyObject = getProxyObject;
    }
  });

  // node_modules/supertokens-js-override/lib/build/index.js
  var require_build = __commonJS({
    "node_modules/supertokens-js-override/lib/build/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.OverrideableBuilder = void 0;
      var getProxyObject_1 = require_getProxyObject();
      var OverrideableBuilder = (
        /** @class */
        (function() {
          function OverrideableBuilder2(originalImplementation) {
            this.layers = [originalImplementation];
            this.proxies = [];
          }
          OverrideableBuilder2.prototype.override = function(overrideFunc) {
            var proxy = (0, getProxyObject_1.getProxyObject)(this.layers[0]);
            var layer = overrideFunc(proxy, this);
            for (var _i = 0, _a2 = Object.keys(this.layers[0]); _i < _a2.length; _i++) {
              var key = _a2[_i];
              if (layer[key] === proxy[key] || key === "_call") {
                delete layer[key];
              } else if (layer[key] === void 0) {
                layer[key] = null;
              }
            }
            this.layers.push(layer);
            this.proxies.push(proxy);
            return this;
          };
          OverrideableBuilder2.prototype.build = function() {
            var _this = this;
            if (this.result) {
              return this.result;
            }
            this.result = {};
            for (var _i = 0, _a2 = this.layers; _i < _a2.length; _i++) {
              var layer = _a2[_i];
              for (var _b = 0, _c = Object.keys(layer); _b < _c.length; _b++) {
                var key = _c[_b];
                var override = layer[key];
                if (override !== void 0) {
                  if (override === null) {
                    this.result[key] = void 0;
                  } else if (typeof override === "function") {
                    this.result[key] = override.bind(this.result);
                  } else {
                    this.result[key] = override;
                  }
                }
              }
            }
            var _loop_1 = function(proxyInd2) {
              var proxy = this_1.proxies[proxyInd2];
              proxy._call = function(fname, args) {
                for (var i = proxyInd2; i >= 0; --i) {
                  var func = _this.layers[i][fname];
                  if (func !== void 0 && func !== null) {
                    return func.bind(_this.result).apply(void 0, args);
                  }
                }
              };
            };
            var this_1 = this;
            for (var proxyInd = 0; proxyInd < this.proxies.length; ++proxyInd) {
              _loop_1(proxyInd);
            }
            return this.result;
          };
          return OverrideableBuilder2;
        })()
      );
      exports.OverrideableBuilder = OverrideableBuilder;
      exports.default = OverrideableBuilder;
    }
  });

  // node_modules/supertokens-website/lib/build/claims/primitiveClaim.js
  var require_primitiveClaim = __commonJS({
    "node_modules/supertokens-website/lib/build/claims/primitiveClaim.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.PrimitiveClaim = void 0;
      var dateProvider_1 = require_dateProvider();
      var PrimitiveClaim = (
        /** @class */
        (function() {
          function PrimitiveClaim2(config) {
            var _this = this;
            this.validators = {
              hasValue: function(val, maxAgeInSeconds, id) {
                if (maxAgeInSeconds === void 0) {
                  maxAgeInSeconds = _this.defaultMaxAgeInSeconds;
                }
                var DateProvider = dateProvider_1.default.getReferenceOrThrow().dateProvider;
                return {
                  id: id !== void 0 ? id : _this.id,
                  refresh: function(ctx) {
                    return _this.refresh(ctx);
                  },
                  shouldRefresh: function(payload, ctx) {
                    if (maxAgeInSeconds !== void 0 && maxAgeInSeconds < DateProvider.getThresholdInSeconds()) {
                      throw new Error(
                        "maxAgeInSeconds must be greater than or equal to the DateProvider threshold value -> ".concat(
                          DateProvider.getThresholdInSeconds()
                        )
                      );
                    }
                    return _this.getValueFromPayload(payload, ctx) === void 0 || // We know payload[this.id] is defined since the value is not undefined in this branch
                    maxAgeInSeconds !== void 0 && payload[_this.id].t < DateProvider.now() - maxAgeInSeconds * 1e3;
                  },
                  validate: function(payload, ctx) {
                    var claimVal = _this.getValueFromPayload(payload, ctx);
                    if (claimVal === void 0) {
                      return {
                        isValid: false,
                        reason: { message: "value does not exist", expectedValue: val, actualValue: claimVal }
                      };
                    }
                    var ageInSeconds = (DateProvider.now() - _this.getLastFetchedTime(payload, ctx)) / 1e3;
                    if (maxAgeInSeconds !== void 0 && ageInSeconds > maxAgeInSeconds) {
                      return {
                        isValid: false,
                        reason: {
                          message: "expired",
                          ageInSeconds,
                          maxAgeInSeconds
                        }
                      };
                    }
                    if (claimVal !== val) {
                      return {
                        isValid: false,
                        reason: { message: "wrong value", expectedValue: val, actualValue: claimVal }
                      };
                    }
                    return { isValid: true };
                  }
                };
              }
            };
            this.id = config.id;
            this.refresh = config.refresh;
            this.defaultMaxAgeInSeconds = config.defaultMaxAgeInSeconds;
          }
          PrimitiveClaim2.prototype.getValueFromPayload = function(payload, _userContext) {
            return payload[this.id] !== void 0 ? payload[this.id].v : void 0;
          };
          PrimitiveClaim2.prototype.getLastFetchedTime = function(payload, _userContext) {
            return payload[this.id] !== void 0 ? payload[this.id].t : void 0;
          };
          return PrimitiveClaim2;
        })()
      );
      exports.PrimitiveClaim = PrimitiveClaim;
    }
  });

  // node_modules/supertokens-website/lib/build/claims/primitiveArrayClaim.js
  var require_primitiveArrayClaim = __commonJS({
    "node_modules/supertokens-website/lib/build/claims/primitiveArrayClaim.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.PrimitiveArrayClaim = void 0;
      var dateProvider_1 = require_dateProvider();
      var PrimitiveArrayClaim = (
        /** @class */
        (function() {
          function PrimitiveArrayClaim2(config) {
            var _this = this;
            this.validators = {
              includes: function(val, maxAgeInSeconds, id) {
                if (maxAgeInSeconds === void 0) {
                  maxAgeInSeconds = _this.defaultMaxAgeInSeconds;
                }
                var DateProvider = dateProvider_1.default.getReferenceOrThrow().dateProvider;
                return {
                  id: id !== void 0 ? id : _this.id,
                  refresh: function(ctx) {
                    return _this.refresh(ctx);
                  },
                  shouldRefresh: function(payload, ctx) {
                    if (maxAgeInSeconds !== void 0 && maxAgeInSeconds < DateProvider.getThresholdInSeconds()) {
                      throw new Error(
                        "maxAgeInSeconds must be greater than or equal to the DateProvider threshold value -> ".concat(
                          DateProvider.getThresholdInSeconds()
                        )
                      );
                    }
                    return _this.getValueFromPayload(payload, ctx) === void 0 || // We know payload[this.id] is defined since the value is not undefined in this branch
                    maxAgeInSeconds !== void 0 && payload[_this.id].t < DateProvider.now() - maxAgeInSeconds * 1e3;
                  },
                  validate: function(payload, ctx) {
                    return __awaiter(_this, void 0, void 0, function() {
                      var claimVal, ageInSeconds;
                      return __generator(this, function(_a2) {
                        claimVal = this.getValueFromPayload(payload, ctx);
                        if (claimVal === void 0) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "value does not exist",
                                expectedToInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        ageInSeconds = (DateProvider.now() - this.getLastFetchedTime(payload, ctx)) / 1e3;
                        if (maxAgeInSeconds !== void 0 && ageInSeconds > maxAgeInSeconds) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "expired",
                                ageInSeconds,
                                maxAgeInSeconds
                              }
                            }
                          ];
                        }
                        if (!claimVal.includes(val)) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "wrong value",
                                expectedToInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        return [2, { isValid: true }];
                      });
                    });
                  }
                };
              },
              excludes: function(val, maxAgeInSeconds, id) {
                if (maxAgeInSeconds === void 0) {
                  maxAgeInSeconds = _this.defaultMaxAgeInSeconds;
                }
                var DateProvider = dateProvider_1.default.getReferenceOrThrow().dateProvider;
                return {
                  id: id !== void 0 ? id : _this.id,
                  refresh: function(ctx) {
                    return _this.refresh(ctx);
                  },
                  shouldRefresh: function(payload, ctx) {
                    if (maxAgeInSeconds !== void 0 && maxAgeInSeconds < DateProvider.getThresholdInSeconds()) {
                      throw new Error(
                        "maxAgeInSeconds must be greater than or equal to the DateProvider threshold value -> ".concat(
                          DateProvider.getThresholdInSeconds()
                        )
                      );
                    }
                    return _this.getValueFromPayload(payload, ctx) === void 0 || // We know payload[this.id] is defined since the value is not undefined in this branch
                    maxAgeInSeconds !== void 0 && payload[_this.id].t < DateProvider.now() - maxAgeInSeconds * 1e3;
                  },
                  validate: function(payload, ctx) {
                    return __awaiter(_this, void 0, void 0, function() {
                      var claimVal, ageInSeconds;
                      return __generator(this, function(_a2) {
                        claimVal = this.getValueFromPayload(payload, ctx);
                        if (claimVal === void 0) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "value does not exist",
                                expectedToNotInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        ageInSeconds = (DateProvider.now() - this.getLastFetchedTime(payload, ctx)) / 1e3;
                        if (maxAgeInSeconds !== void 0 && ageInSeconds > maxAgeInSeconds) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "expired",
                                ageInSeconds,
                                maxAgeInSeconds
                              }
                            }
                          ];
                        }
                        if (claimVal.includes(val)) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "wrong value",
                                expectedToNotInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        return [2, { isValid: true }];
                      });
                    });
                  }
                };
              },
              includesAll: function(val, maxAgeInSeconds, id) {
                if (maxAgeInSeconds === void 0) {
                  maxAgeInSeconds = _this.defaultMaxAgeInSeconds;
                }
                var DateProvider = dateProvider_1.default.getReferenceOrThrow().dateProvider;
                return {
                  id: id !== void 0 ? id : _this.id,
                  refresh: function(ctx) {
                    return _this.refresh(ctx);
                  },
                  shouldRefresh: function(payload, ctx) {
                    if (maxAgeInSeconds !== void 0 && maxAgeInSeconds < DateProvider.getThresholdInSeconds()) {
                      throw new Error(
                        "maxAgeInSeconds must be greater than or equal to the DateProvider threshold value -> ".concat(
                          DateProvider.getThresholdInSeconds()
                        )
                      );
                    }
                    return _this.getValueFromPayload(payload, ctx) === void 0 || // We know payload[this.id] is defined since the value is not undefined in this branch
                    maxAgeInSeconds !== void 0 && payload[_this.id].t < DateProvider.now() - maxAgeInSeconds * 1e3;
                  },
                  validate: function(payload, ctx) {
                    return __awaiter(_this, void 0, void 0, function() {
                      var claimVal, ageInSeconds, claimSet, isValid;
                      return __generator(this, function(_a2) {
                        claimVal = this.getValueFromPayload(payload, ctx);
                        if (claimVal === void 0) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "value does not exist",
                                expectedToInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        ageInSeconds = (DateProvider.now() - this.getLastFetchedTime(payload, ctx)) / 1e3;
                        if (maxAgeInSeconds !== void 0 && ageInSeconds > maxAgeInSeconds) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "expired",
                                ageInSeconds,
                                maxAgeInSeconds
                              }
                            }
                          ];
                        }
                        claimSet = new Set(claimVal);
                        isValid = val.every(function(v) {
                          return claimSet.has(v);
                        });
                        return [
                          2,
                          isValid ? { isValid } : {
                            isValid,
                            reason: {
                              message: "wrong value",
                              expectedToInclude: val,
                              actualValue: claimVal
                            }
                          }
                        ];
                      });
                    });
                  }
                };
              },
              includesAny: function(val, maxAgeInSeconds, id) {
                if (maxAgeInSeconds === void 0) {
                  maxAgeInSeconds = _this.defaultMaxAgeInSeconds;
                }
                var DateProvider = dateProvider_1.default.getReferenceOrThrow().dateProvider;
                return {
                  id: id !== void 0 ? id : _this.id,
                  refresh: function(ctx) {
                    return _this.refresh(ctx);
                  },
                  shouldRefresh: function(payload, ctx) {
                    if (maxAgeInSeconds !== void 0 && maxAgeInSeconds < DateProvider.getThresholdInSeconds()) {
                      throw new Error(
                        "maxAgeInSeconds must be greater than or equal to the DateProvider threshold value -> ".concat(
                          DateProvider.getThresholdInSeconds()
                        )
                      );
                    }
                    return _this.getValueFromPayload(payload, ctx) === void 0 || // We know payload[this.id] is defined since the value is not undefined in this branch
                    maxAgeInSeconds !== void 0 && payload[_this.id].t < DateProvider.now() - maxAgeInSeconds * 1e3;
                  },
                  validate: function(payload, ctx) {
                    return __awaiter(_this, void 0, void 0, function() {
                      var claimVal, ageInSeconds, claimSet, isValid;
                      return __generator(this, function(_a2) {
                        claimVal = this.getValueFromPayload(payload, ctx);
                        if (claimVal === void 0) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "value does not exist",
                                expectedToInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        ageInSeconds = (DateProvider.now() - this.getLastFetchedTime(payload, ctx)) / 1e3;
                        if (maxAgeInSeconds !== void 0 && ageInSeconds > maxAgeInSeconds) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "expired",
                                ageInSeconds,
                                maxAgeInSeconds
                              }
                            }
                          ];
                        }
                        claimSet = new Set(claimVal);
                        isValid = val.some(function(v) {
                          return claimSet.has(v);
                        });
                        return [
                          2,
                          isValid ? { isValid } : {
                            isValid,
                            reason: {
                              message: "wrong value",
                              expectedToIncludeAtLeastOneOf: val,
                              actualValue: claimVal
                            }
                          }
                        ];
                      });
                    });
                  }
                };
              },
              excludesAll: function(val, maxAgeInSeconds, id) {
                if (maxAgeInSeconds === void 0) {
                  maxAgeInSeconds = _this.defaultMaxAgeInSeconds;
                }
                var DateProvider = dateProvider_1.default.getReferenceOrThrow().dateProvider;
                return {
                  id: id !== void 0 ? id : _this.id,
                  refresh: function(ctx) {
                    return _this.refresh(ctx);
                  },
                  shouldRefresh: function(payload, ctx) {
                    if (maxAgeInSeconds !== void 0 && maxAgeInSeconds < DateProvider.getThresholdInSeconds()) {
                      throw new Error(
                        "maxAgeInSeconds must be greater than or equal to the DateProvider threshold value -> ".concat(
                          DateProvider.getThresholdInSeconds()
                        )
                      );
                    }
                    return _this.getValueFromPayload(payload, ctx) === void 0 || // We know payload[this.id] is defined since the value is not undefined in this branch
                    maxAgeInSeconds !== void 0 && payload[_this.id].t < DateProvider.now() - maxAgeInSeconds * 1e3;
                  },
                  validate: function(payload, ctx) {
                    return __awaiter(_this, void 0, void 0, function() {
                      var claimVal, ageInSeconds, claimSet, isValid;
                      return __generator(this, function(_a2) {
                        claimVal = this.getValueFromPayload(payload, ctx);
                        if (claimVal === void 0) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "value does not exist",
                                expectedToNotInclude: val,
                                actualValue: claimVal
                              }
                            }
                          ];
                        }
                        ageInSeconds = (DateProvider.now() - this.getLastFetchedTime(payload, ctx)) / 1e3;
                        if (maxAgeInSeconds !== void 0 && ageInSeconds > maxAgeInSeconds) {
                          return [
                            2,
                            {
                              isValid: false,
                              reason: {
                                message: "expired",
                                ageInSeconds,
                                maxAgeInSeconds
                              }
                            }
                          ];
                        }
                        claimSet = new Set(claimVal);
                        isValid = val.every(function(v) {
                          return !claimSet.has(v);
                        });
                        return [
                          2,
                          isValid ? { isValid } : {
                            isValid,
                            reason: {
                              message: "wrong value",
                              expectedToNotInclude: val,
                              actualValue: claimVal
                            }
                          }
                        ];
                      });
                    });
                  }
                };
              }
            };
            this.id = config.id;
            this.refresh = config.refresh;
            this.defaultMaxAgeInSeconds = config.defaultMaxAgeInSeconds;
          }
          PrimitiveArrayClaim2.prototype.getValueFromPayload = function(payload, _userContext) {
            return payload[this.id] !== void 0 ? payload[this.id].v : void 0;
          };
          PrimitiveArrayClaim2.prototype.getLastFetchedTime = function(payload, _userContext) {
            return payload[this.id] !== void 0 ? payload[this.id].t : void 0;
          };
          return PrimitiveArrayClaim2;
        })()
      );
      exports.PrimitiveArrayClaim = PrimitiveArrayClaim;
    }
  });

  // node_modules/supertokens-website/lib/build/claims/booleanClaim.js
  var require_booleanClaim = __commonJS({
    "node_modules/supertokens-website/lib/build/claims/booleanClaim.js"(exports) {
      "use strict";
      var __extends = exports && exports.__extends || /* @__PURE__ */ (function() {
        var extendStatics = function(d, b) {
          extendStatics = Object.setPrototypeOf || { __proto__: [] } instanceof Array && function(d2, b2) {
            d2.__proto__ = b2;
          } || function(d2, b2) {
            for (var p in b2) if (Object.prototype.hasOwnProperty.call(b2, p)) d2[p] = b2[p];
          };
          return extendStatics(d, b);
        };
        return function(d, b) {
          if (typeof b !== "function" && b !== null)
            throw new TypeError("Class extends value " + String(b) + " is not a constructor or null");
          extendStatics(d, b);
          function __() {
            this.constructor = d;
          }
          d.prototype = b === null ? Object.create(b) : (__.prototype = b.prototype, new __());
        };
      })();
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.BooleanClaim = void 0;
      var primitiveClaim_1 = require_primitiveClaim();
      var BooleanClaim = (
        /** @class */
        (function(_super) {
          __extends(BooleanClaim2, _super);
          function BooleanClaim2(config) {
            var _this = _super.call(this, config) || this;
            _this.validators = __assign(__assign({}, _this.validators), {
              isTrue: function(maxAge) {
                return _this.validators.hasValue(true, maxAge);
              },
              isFalse: function(maxAge) {
                return _this.validators.hasValue(false, maxAge);
              }
            });
            return _this;
          }
          return BooleanClaim2;
        })(primitiveClaim_1.PrimitiveClaim)
      );
      exports.BooleanClaim = BooleanClaim;
    }
  });

  // node_modules/supertokens-website/lib/build/index.js
  var require_build2 = __commonJS({
    "node_modules/supertokens-website/lib/build/index.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.BooleanClaim = exports.PrimitiveArrayClaim = exports.PrimitiveClaim = exports.getInvalidClaimsFromResponse = exports.getClaimValue = exports.validateClaims = exports.signOut = exports.addAxiosInterceptors = exports.doesSessionExist = exports.attemptRefreshingSession = exports.getAccessToken = exports.getAccessTokenPayloadSecurely = exports.getUserId = exports.init = void 0;
      var fetch_1 = require_fetch();
      var recipeImplementation_1 = require_recipeImplementation();
      var supertokens_js_override_1 = require_build();
      var utils_1 = require_utils();
      var cookieHandler_1 = require_cookieHandler();
      var windowHandler_1 = require_windowHandler();
      var lockFactory_1 = require_lockFactory();
      var sessionClaimValidatorStore_1 = require_sessionClaimValidatorStore();
      var logger_1 = require_logger();
      var dateProvider_1 = require_dateProvider();
      var AuthHttpRequest = (
        /** @class */
        (function() {
          function AuthHttpRequest2() {
          }
          AuthHttpRequest2.init = function(options) {
            cookieHandler_1.default.init(options.cookieHandler);
            windowHandler_1.default.init(options.windowHandler);
            dateProvider_1.default.init(options.dateProvider);
            lockFactory_1.default.init(
              options.lockFactory,
              windowHandler_1.default.getReferenceOrThrow().windowHandler.localStorage
            );
            var config = (0, utils_1.validateAndNormaliseInputOrThrowError)(options);
            if (options.enableDebugLogs !== void 0 && options.enableDebugLogs) {
              (0, logger_1.enableLogging)();
            }
            var recipeImpl = new supertokens_js_override_1.default(
              (0, recipeImplementation_1.default)({
                onHandleEvent: config.onHandleEvent,
                preAPIHook: config.preAPIHook,
                postAPIHook: config.postAPIHook,
                sessionExpiredStatusCode: config.sessionExpiredStatusCode
              })
            ).override(config.override.functions).build();
            fetch_1.default.init(config, recipeImpl);
            AuthHttpRequest2.axiosInterceptorQueue.forEach(function(f) {
              f();
            });
            AuthHttpRequest2.axiosInterceptorQueue = [];
          };
          AuthHttpRequest2.getUserId = function(input) {
            return fetch_1.default.recipeImpl.getUserId({
              userContext: (0, utils_1.getNormalisedUserContext)(input === void 0 ? void 0 : input.userContext)
            });
          };
          AuthHttpRequest2.getAccessTokenPayloadSecurely = function(input) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_b) {
                return [
                  2,
                  fetch_1.default.recipeImpl.getAccessTokenPayloadSecurely({
                    userContext: (0, utils_1.getNormalisedUserContext)(
                      input === void 0 ? void 0 : input.userContext
                    )
                  })
                ];
              });
            });
          };
          var _a2;
          _a2 = AuthHttpRequest2;
          AuthHttpRequest2.axiosInterceptorQueue = [];
          AuthHttpRequest2.attemptRefreshingSession = function() {
            return __awaiter(void 0, void 0, void 0, function() {
              return __generator(_a2, function(_b) {
                return [2, fetch_1.default.attemptRefreshingSession()];
              });
            });
          };
          AuthHttpRequest2.doesSessionExist = function(input) {
            return fetch_1.default.recipeImpl.doesSessionExist({
              userContext: (0, utils_1.getNormalisedUserContext)(input === void 0 ? void 0 : input.userContext)
            });
          };
          AuthHttpRequest2.addAxiosInterceptors = function(axiosInstance, userContext) {
            if (!fetch_1.default.initCalled) {
              AuthHttpRequest2.axiosInterceptorQueue.push(function() {
                fetch_1.default.recipeImpl.addAxiosInterceptors({
                  axiosInstance,
                  userContext: (0, utils_1.getNormalisedUserContext)(userContext)
                });
              });
            } else {
              fetch_1.default.recipeImpl.addAxiosInterceptors({
                axiosInstance,
                userContext: (0, utils_1.getNormalisedUserContext)(userContext)
              });
            }
          };
          AuthHttpRequest2.signOut = function(input) {
            return fetch_1.default.recipeImpl.signOut({
              userContext: (0, utils_1.getNormalisedUserContext)(input === void 0 ? void 0 : input.userContext)
            });
          };
          AuthHttpRequest2.getInvalidClaimsFromResponse = function(input) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_b) {
                return [
                  2,
                  fetch_1.default.recipeImpl.getInvalidClaimsFromResponse({
                    response: input.response,
                    userContext: (0, utils_1.getNormalisedUserContext)(input.userContext)
                  })
                ];
              });
            });
          };
          AuthHttpRequest2.getClaimValue = function(input) {
            return __awaiter(this, void 0, void 0, function() {
              var userContext, accessTokenPayload;
              return __generator(this, function(_b) {
                switch (_b.label) {
                  case 0:
                    userContext = (0, utils_1.getNormalisedUserContext)(
                      input === void 0 ? void 0 : input.userContext
                    );
                    return [
                      4,
                      AuthHttpRequest2.getAccessTokenPayloadSecurely({ userContext })
                    ];
                  case 1:
                    accessTokenPayload = _b.sent();
                    return [2, input.claim.getValueFromPayload(accessTokenPayload, userContext)];
                }
              });
            });
          };
          AuthHttpRequest2.validateClaims = function(overrideGlobalClaimValidators, userContext) {
            var normalisedUserContext = (0, utils_1.getNormalisedUserContext)(userContext);
            var claimValidatorsAddedByOtherRecipes = sessionClaimValidatorStore_1.SessionClaimValidatorStore.getClaimValidatorsAddedByOtherRecipes();
            var globalClaimValidators = fetch_1.default.recipeImpl.getGlobalClaimValidators({
              claimValidatorsAddedByOtherRecipes,
              userContext: normalisedUserContext
            });
            var claimValidators = overrideGlobalClaimValidators !== void 0 ? overrideGlobalClaimValidators(globalClaimValidators, normalisedUserContext) : globalClaimValidators;
            if (claimValidators.length === 0) {
              return [];
            }
            return fetch_1.default.recipeImpl.validateClaims({
              claimValidators,
              userContext: (0, utils_1.getNormalisedUserContext)(userContext)
            });
          };
          AuthHttpRequest2.getAccessToken = function(input) {
            return __awaiter(void 0, void 0, void 0, function() {
              return __generator(_a2, function(_b) {
                switch (_b.label) {
                  case 0:
                    return [
                      4,
                      fetch_1.default.recipeImpl.doesSessionExist({
                        userContext: (0, utils_1.getNormalisedUserContext)(
                          input === void 0 ? void 0 : input.userContext
                        )
                      })
                    ];
                  case 1:
                    if (_b.sent()) {
                      return [2, (0, fetch_1.getTokenForHeaderAuth)("access")];
                    }
                    return [2, void 0];
                }
              });
            });
          };
          return AuthHttpRequest2;
        })()
      );
      exports.default = AuthHttpRequest;
      exports.init = AuthHttpRequest.init;
      exports.getUserId = AuthHttpRequest.getUserId;
      exports.getAccessTokenPayloadSecurely = AuthHttpRequest.getAccessTokenPayloadSecurely;
      exports.getAccessToken = AuthHttpRequest.getAccessToken;
      exports.attemptRefreshingSession = AuthHttpRequest.attemptRefreshingSession;
      exports.doesSessionExist = AuthHttpRequest.doesSessionExist;
      exports.addAxiosInterceptors = AuthHttpRequest.addAxiosInterceptors;
      exports.signOut = AuthHttpRequest.signOut;
      exports.validateClaims = AuthHttpRequest.validateClaims;
      exports.getClaimValue = AuthHttpRequest.getClaimValue;
      exports.getInvalidClaimsFromResponse = AuthHttpRequest.getInvalidClaimsFromResponse;
      var primitiveClaim_1 = require_primitiveClaim();
      Object.defineProperty(exports, "PrimitiveClaim", {
        enumerable: true,
        get: function() {
          return primitiveClaim_1.PrimitiveClaim;
        }
      });
      var primitiveArrayClaim_1 = require_primitiveArrayClaim();
      Object.defineProperty(exports, "PrimitiveArrayClaim", {
        enumerable: true,
        get: function() {
          return primitiveArrayClaim_1.PrimitiveArrayClaim;
        }
      });
      var booleanClaim_1 = require_booleanClaim();
      Object.defineProperty(exports, "BooleanClaim", {
        enumerable: true,
        get: function() {
          return booleanClaim_1.BooleanClaim;
        }
      });
    }
  });

  // node_modules/supertokens-website/index.js
  var require_supertokens_website = __commonJS({
    "node_modules/supertokens-website/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_build2());
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/emailverification/constants.js
  var require_constants2 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/emailverification/constants.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.EMAILVERIFICATION_CLAIM_ID = void 0;
      exports.EMAILVERIFICATION_CLAIM_ID = "st-ev";
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/session/recipe.js
  var require_recipe = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/session/recipe.js"(exports) {
      "use strict";
      var __extends = exports && exports.__extends || /* @__PURE__ */ (function() {
        var extendStatics = function(d, b) {
          extendStatics = Object.setPrototypeOf || { __proto__: [] } instanceof Array && function(d2, b2) {
            d2.__proto__ = b2;
          } || function(d2, b2) {
            for (var p in b2) if (Object.prototype.hasOwnProperty.call(b2, p)) d2[p] = b2[p];
          };
          return extendStatics(d, b);
        };
        return function(d, b) {
          if (typeof b !== "function" && b !== null)
            throw new TypeError("Class extends value " + String(b) + " is not a constructor or null");
          extendStatics(d, b);
          function __() {
            this.constructor = d;
          }
          d.prototype = b === null ? Object.create(b) : (__.prototype = b.prototype, new __());
        };
      })();
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      var __spreadArray = exports && exports.__spreadArray || function(to, from, pack) {
        if (pack || arguments.length === 2)
          for (var i = 0, l = from.length, ar; i < l; i++) {
            if (ar || !(i in from)) {
              if (!ar) ar = Array.prototype.slice.call(from, 0, i);
              ar[i] = from[i];
            }
          }
        return to.concat(ar || Array.prototype.slice.call(from));
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.Recipe = void 0;
      var recipeModule_1 = require_recipeModule();
      var supertokens_website_1 = require_supertokens_website();
      var utils_1 = require_utils2();
      var constants_1 = require_constants2();
      var priorityValidatorIds = [constants_1.EMAILVERIFICATION_CLAIM_ID];
      var Recipe = (
        /** @class */
        (function(_super) {
          __extends(Recipe2, _super);
          function Recipe2(config) {
            var _this = _super.call(this, config) || this;
            _this.getUserId = function(input) {
              return supertokens_website_1.default.getUserId({
                userContext: input.userContext
              });
            };
            _this.getAccessToken = function(input) {
              return __awaiter(_this, void 0, void 0, function() {
                return __generator(this, function(_a2) {
                  return [
                    2,
                    supertokens_website_1.default.getAccessToken({
                      userContext: input.userContext
                    })
                  ];
                });
              });
            };
            _this.getAccessTokenPayloadSecurely = function(input) {
              return __awaiter(_this, void 0, void 0, function() {
                return __generator(this, function(_a2) {
                  return [
                    2,
                    supertokens_website_1.default.getAccessTokenPayloadSecurely({
                      userContext: input.userContext
                    })
                  ];
                });
              });
            };
            _this.doesSessionExist = function(input) {
              return supertokens_website_1.default.doesSessionExist({
                userContext: input.userContext
              });
            };
            _this.signOut = function(input) {
              return supertokens_website_1.default.signOut({
                userContext: input.userContext
              });
            };
            _this.attemptRefreshingSession = function() {
              return __awaiter(_this, void 0, void 0, function() {
                return __generator(this, function(_a2) {
                  return [2, supertokens_website_1.default.attemptRefreshingSession()];
                });
              });
            };
            _this.validateClaims = function(input) {
              return supertokens_website_1.default.validateClaims(input.overrideGlobalClaimValidators, input.userContext);
            };
            supertokens_website_1.default.init(
              __assign(__assign({}, config), {
                override: {
                  functions: function(originalImpl, builder) {
                    var _a2;
                    builder.override(function(oI) {
                      return __assign(__assign({}, oI), {
                        getGlobalClaimValidators: function(input) {
                          var res = oI.getGlobalClaimValidators(input);
                          return __spreadArray(
                            __spreadArray(
                              [],
                              res.filter(function(x) {
                                return priorityValidatorIds.includes(x.id);
                              }),
                              true
                            ),
                            res.filter(function(x) {
                              return !priorityValidatorIds.includes(x.id);
                            }),
                            true
                          );
                        }
                      });
                    });
                    if ((_a2 = config.override) === null || _a2 === void 0 ? void 0 : _a2.functions) {
                      builder.override(config.override.functions);
                    }
                    return originalImpl;
                  }
                },
                preAPIHook: function(context) {
                  return __awaiter(_this, void 0, void 0, function() {
                    var headers, response;
                    return __generator(this, function(_a2) {
                      headers = new Headers(context.requestInit.headers);
                      headers.set("rid", config.recipeId);
                      response = __assign(__assign({}, context), {
                        requestInit: __assign(__assign({}, context.requestInit), { headers })
                      });
                      if (config.preAPIHook === void 0) {
                        return [2, response];
                      } else {
                        return [2, config.preAPIHook(context)];
                      }
                      return [
                        2
                        /*return*/
                      ];
                    });
                  });
                },
                apiDomain: config.appInfo.apiDomain.getAsStringDangerous(),
                apiBasePath: config.appInfo.apiBasePath.getAsStringDangerous()
              })
            );
            return _this;
          }
          Recipe2.init = function(config) {
            return function(appInfo, _clientType, enableDebugLogs, overrideMaps) {
              Recipe2.instance = new Recipe2(
                __assign(
                  __assign(
                    {},
                    (0, utils_1.applyPlugins)(
                      Recipe2.RECIPE_ID,
                      config,
                      overrideMaps !== null && overrideMaps !== void 0 ? overrideMaps : []
                    )
                  ),
                  { appInfo, recipeId: Recipe2.RECIPE_ID, enableDebugLogs }
                )
              );
              return Recipe2.instance;
            };
          };
          Recipe2.prototype.getClaimValue = function(input) {
            return supertokens_website_1.default.getClaimValue(input);
          };
          Recipe2.prototype.getInvalidClaimsFromResponse = function(input) {
            return supertokens_website_1.default.getInvalidClaimsFromResponse(input);
          };
          Recipe2.addAxiosInterceptors = function(axiosInstance, userContext) {
            return supertokens_website_1.default.addAxiosInterceptors(axiosInstance, userContext);
          };
          Recipe2.getInstanceOrThrow = function() {
            if (Recipe2.instance === void 0) {
              var error = "No instance of Session found. Ensure that the 'Session.init' method is called within the 'SuperTokens.init' recipeList.";
              error = (0, utils_1.checkForSSRErrorAndAppendIfNeeded)(error);
              throw Error(error);
            }
            return Recipe2.instance;
          };
          Recipe2.reset = function() {
            if (!(0, utils_1.isTest)()) {
              return;
            }
            Recipe2.instance = void 0;
            return;
          };
          Recipe2.RECIPE_ID = "session";
          return Recipe2;
        })(recipeModule_1.default)
      );
      exports.Recipe = Recipe;
      exports.default = Recipe;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/session/index.js
  var require_session = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/session/index.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.getInvalidClaimsFromResponse = exports.getClaimValue = exports.validateClaims = exports.signOut = exports.addAxiosInterceptors = exports.doesSessionExist = exports.attemptRefreshingSession = exports.getAccessToken = exports.getAccessTokenPayloadSecurely = exports.getUserId = exports.init = exports.BooleanClaim = exports.PrimitiveArrayClaim = exports.PrimitiveClaim = void 0;
      var utils_1 = require_utils2();
      var recipe_1 = require_recipe();
      var RecipeWrapper = (
        /** @class */
        (function() {
          function RecipeWrapper2() {
          }
          RecipeWrapper2.init = function(config) {
            return recipe_1.default.init(config);
          };
          RecipeWrapper2.getUserId = function(input) {
            return recipe_1.default.getInstanceOrThrow().getUserId({
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          RecipeWrapper2.getAccessToken = function(input) {
            return recipe_1.default.getInstanceOrThrow().getAccessToken({
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          RecipeWrapper2.getAccessTokenPayloadSecurely = function(input) {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                return [
                  2,
                  recipe_1.default.getInstanceOrThrow().getAccessTokenPayloadSecurely({
                    userContext: (0, utils_1.getNormalisedUserContext)(
                      input === null || input === void 0 ? void 0 : input.userContext
                    )
                  })
                ];
              });
            });
          };
          RecipeWrapper2.attemptRefreshingSession = function() {
            return __awaiter(this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                return [2, recipe_1.default.getInstanceOrThrow().attemptRefreshingSession()];
              });
            });
          };
          RecipeWrapper2.doesSessionExist = function(input) {
            return recipe_1.default.getInstanceOrThrow().doesSessionExist({
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          RecipeWrapper2.addAxiosInterceptors = function(axiosInstance, userContext) {
            return recipe_1.default.addAxiosInterceptors(axiosInstance, (0, utils_1.getNormalisedUserContext)(userContext));
          };
          RecipeWrapper2.signOut = function(input) {
            return recipe_1.default.getInstanceOrThrow().signOut({
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          RecipeWrapper2.getClaimValue = function(input) {
            return recipe_1.default.getInstanceOrThrow().getClaimValue({
              claim: input.claim,
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          RecipeWrapper2.validateClaims = function(input) {
            return recipe_1.default.getInstanceOrThrow().validateClaims({
              overrideGlobalClaimValidators: input === null || input === void 0 ? void 0 : input.overrideGlobalClaimValidators,
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          RecipeWrapper2.getInvalidClaimsFromResponse = function(input) {
            return recipe_1.default.getInstanceOrThrow().getInvalidClaimsFromResponse({
              response: input.response,
              userContext: (0, utils_1.getNormalisedUserContext)(
                input === null || input === void 0 ? void 0 : input.userContext
              )
            });
          };
          return RecipeWrapper2;
        })()
      );
      exports.default = RecipeWrapper;
      var init = RecipeWrapper.init;
      exports.init = init;
      var getUserId = RecipeWrapper.getUserId;
      exports.getUserId = getUserId;
      var getAccessTokenPayloadSecurely = RecipeWrapper.getAccessTokenPayloadSecurely;
      exports.getAccessTokenPayloadSecurely = getAccessTokenPayloadSecurely;
      var getAccessToken = RecipeWrapper.getAccessToken;
      exports.getAccessToken = getAccessToken;
      var attemptRefreshingSession = RecipeWrapper.attemptRefreshingSession;
      exports.attemptRefreshingSession = attemptRefreshingSession;
      var doesSessionExist = RecipeWrapper.doesSessionExist;
      exports.doesSessionExist = doesSessionExist;
      var addAxiosInterceptors = RecipeWrapper.addAxiosInterceptors;
      exports.addAxiosInterceptors = addAxiosInterceptors;
      var signOut = RecipeWrapper.signOut;
      exports.signOut = signOut;
      var validateClaims = RecipeWrapper.validateClaims;
      exports.validateClaims = validateClaims;
      var getClaimValue = RecipeWrapper.getClaimValue;
      exports.getClaimValue = getClaimValue;
      var getInvalidClaimsFromResponse = RecipeWrapper.getInvalidClaimsFromResponse;
      exports.getInvalidClaimsFromResponse = getInvalidClaimsFromResponse;
      var supertokens_website_1 = require_supertokens_website();
      Object.defineProperty(exports, "PrimitiveClaim", {
        enumerable: true,
        get: function() {
          return supertokens_website_1.PrimitiveClaim;
        }
      });
      Object.defineProperty(exports, "PrimitiveArrayClaim", {
        enumerable: true,
        get: function() {
          return supertokens_website_1.PrimitiveArrayClaim;
        }
      });
      Object.defineProperty(exports, "BooleanClaim", {
        enumerable: true,
        get: function() {
          return supertokens_website_1.BooleanClaim;
        }
      });
    }
  });

  // node_modules/supertokens-web-js/recipe/session/index.js
  var require_session2 = __commonJS({
    "node_modules/supertokens-web-js/recipe/session/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_session());
    }
  });

  // node_modules/supertokens-website/utils/cookieHandler/index.js
  var require_cookieHandler2 = __commonJS({
    "node_modules/supertokens-website/utils/cookieHandler/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_cookieHandler());
    }
  });

  // node_modules/supertokens-web-js/lib/build/cookieHandler/index.js
  var require_cookieHandler3 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/cookieHandler/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.CookieHandlerReference = void 0;
      var cookieHandler_1 = require_cookieHandler2();
      Object.defineProperty(exports, "CookieHandlerReference", {
        enumerable: true,
        get: function() {
          return cookieHandler_1.CookieHandlerReference;
        }
      });
    }
  });

  // node_modules/supertokens-web-js/lib/build/postSuperTokensInitCallbacks.js
  var require_postSuperTokensInitCallbacks = __commonJS({
    "node_modules/supertokens-web-js/lib/build/postSuperTokensInitCallbacks.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.PostSuperTokensInitCallbacks = void 0;
      var PostSuperTokensInitCallbacks = (
        /** @class */
        (function() {
          function PostSuperTokensInitCallbacks2() {
          }
          PostSuperTokensInitCallbacks2.addPostInitCallback = function(cb) {
            PostSuperTokensInitCallbacks2.postInitCallbacks.push(cb);
          };
          PostSuperTokensInitCallbacks2.runPostInitCallbacks = function() {
            for (var _i = 0, _a2 = PostSuperTokensInitCallbacks2.postInitCallbacks; _i < _a2.length; _i++) {
              var cb = _a2[_i];
              cb();
            }
          };
          PostSuperTokensInitCallbacks2.postInitCallbacks = [];
          return PostSuperTokensInitCallbacks2;
        })()
      );
      exports.PostSuperTokensInitCallbacks = PostSuperTokensInitCallbacks;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/recipeModule/utils.js
  var require_utils3 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/recipeModule/utils.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.normaliseRecipeModuleConfig = void 0;
      function normaliseRecipeModuleConfig(config) {
        var _this = this;
        var preAPIHook = config.preAPIHook;
        if (preAPIHook === void 0) {
          preAPIHook = function(context) {
            return __awaiter(_this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                return [2, context];
              });
            });
          };
        }
        var postAPIHook = config.postAPIHook;
        if (postAPIHook === void 0) {
          postAPIHook = function() {
            return __awaiter(_this, void 0, void 0, function() {
              return __generator(this, function(_a2) {
                return [
                  2
                  /*return*/
                ];
              });
            });
          };
        }
        return {
          recipeId: config.recipeId,
          appInfo: config.appInfo,
          clientType: config.clientType,
          preAPIHook,
          postAPIHook
        };
      }
      exports.normaliseRecipeModuleConfig = normaliseRecipeModuleConfig;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/authRecipe/utils.js
  var require_utils4 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/authRecipe/utils.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.normaliseAuthRecipe = void 0;
      var utils_1 = require_utils3();
      function normaliseAuthRecipe(config) {
        return (0, utils_1.normaliseRecipeModuleConfig)(config);
      }
      exports.normaliseAuthRecipe = normaliseAuthRecipe;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/multitenancy/utils.js
  var require_utils5 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/multitenancy/utils.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.normaliseUserInput = void 0;
      var utils_1 = require_utils4();
      function normaliseUserInput(config) {
        var override = __assign(
          {
            functions: function(originalImplementation) {
              return originalImplementation;
            }
          },
          config.override
        );
        return __assign(__assign({}, (0, utils_1.normaliseAuthRecipe)(config)), { override });
      }
      exports.normaliseUserInput = normaliseUserInput;
    }
  });

  // node_modules/supertokens-web-js/lib/build/version.js
  var require_version2 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/version.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.supported_fdi = exports.package_version = void 0;
      exports.package_version = "0.16.0";
      exports.supported_fdi = ["3.1", "4.0", "4.1", "4.2"];
    }
  });

  // node_modules/supertokens-website/utils/error/index.js
  var require_error2 = __commonJS({
    "node_modules/supertokens-website/utils/error/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      var d = require_error();
      if (d.default !== void 0) {
        __export2(d);
      } else {
        __export2({
          default: d,
          ...d
        });
      }
    }
  });

  // node_modules/supertokens-web-js/lib/build/error.js
  var require_error3 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/error.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      var error_1 = require_error2();
      exports.default = error_1.STGeneralError;
    }
  });

  // node_modules/supertokens-web-js/lib/build/querier.js
  var require_querier = __commonJS({
    "node_modules/supertokens-web-js/lib/build/querier.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      var normalisedURLPath_1 = require_normalisedURLPath();
      var version_1 = require_version2();
      var error_1 = require_error3();
      var Querier = (
        /** @class */
        (function() {
          function Querier2(recipeId, appInfo) {
            var _this = this;
            this.recipeId = recipeId;
            this.appInfo = appInfo;
            this.getPath = function(path) {
              var _b, _c;
              var template = typeof path === "string" ? path : path.path;
              var pathParams = typeof path === "string" ? {} : (_b = path.pathParams) !== null && _b !== void 0 ? _b : {};
              var queryParams = typeof path === "string" ? {} : (_c = path.queryParams) !== null && _c !== void 0 ? _c : {};
              var populated = String(template);
              for (var _i = 0, _d = Object.entries(pathParams); _i < _d.length; _i++) {
                var _e = _d[_i], key = _e[0], value = _e[1];
                populated = populated.replace(new RegExp("<".concat(key, ">"), "g"), String(value));
              }
              populated = new normalisedURLPath_1.default(populated).getAsStringDangerous();
              if (populated.startsWith("/public/")) {
                populated = populated.substring(7);
              }
              var searchParams = new URLSearchParams(queryParams);
              var stringifiedSearchParams = searchParams.toString();
              if (stringifiedSearchParams.length > 0) {
                populated += "?" + searchParams.toString();
              }
              return populated;
            };
            this.safelyStringifyBody = function(body) {
              return body ? JSON.stringify(body) : "{}";
            };
            this.get = function(template, config, preAPIHook, postAPIHook) {
              return __awaiter(_this, void 0, void 0, function() {
                var path, result, jsonBody;
                return __generator(this, function(_b) {
                  switch (_b.label) {
                    case 0:
                      path = this.getFullUrl(template);
                      return [
                        4,
                        this.fetch(
                          path,
                          __assign(__assign({ method: "GET" }, config), { body: void 0 }),
                          preAPIHook,
                          postAPIHook
                        )
                      ];
                    case 1:
                      result = _b.sent();
                      return [4, this.getResponseJsonOrThrowGeneralError(result)];
                    case 2:
                      jsonBody = _b.sent();
                      return [
                        2,
                        {
                          jsonBody,
                          fetchResponse: result
                        }
                      ];
                  }
                });
              });
            };
            this.post = function(template, config, preAPIHook, postAPIHook) {
              return __awaiter(_this, void 0, void 0, function() {
                var result, jsonBody;
                return __generator(this, function(_b) {
                  switch (_b.label) {
                    case 0:
                      return [
                        4,
                        this.fetch(
                          this.getFullUrl(template),
                          __assign(__assign({ method: "POST" }, config), {
                            body: this.safelyStringifyBody(config.body)
                          }),
                          preAPIHook,
                          postAPIHook
                        )
                      ];
                    case 1:
                      result = _b.sent();
                      return [4, this.getResponseJsonOrThrowGeneralError(result)];
                    case 2:
                      jsonBody = _b.sent();
                      return [
                        2,
                        {
                          jsonBody,
                          fetchResponse: result
                        }
                      ];
                  }
                });
              });
            };
            this.delete = function(template, config, preAPIHook, postAPIHook) {
              return __awaiter(_this, void 0, void 0, function() {
                var result, jsonBody;
                return __generator(this, function(_b) {
                  switch (_b.label) {
                    case 0:
                      return [
                        4,
                        this.fetch(
                          this.getFullUrl(template),
                          __assign(__assign({ method: "DELETE" }, config), {
                            body: this.safelyStringifyBody(config.body)
                          }),
                          preAPIHook,
                          postAPIHook
                        )
                      ];
                    case 1:
                      result = _b.sent();
                      return [4, this.getResponseJsonOrThrowGeneralError(result)];
                    case 2:
                      jsonBody = _b.sent();
                      return [
                        2,
                        {
                          jsonBody,
                          fetchResponse: result
                        }
                      ];
                  }
                });
              });
            };
            this.put = function(template, config, preAPIHook, postAPIHook) {
              return __awaiter(_this, void 0, void 0, function() {
                var result, jsonBody;
                return __generator(this, function(_b) {
                  switch (_b.label) {
                    case 0:
                      return [
                        4,
                        this.fetch(
                          this.getFullUrl(template),
                          __assign(__assign({ method: "PUT" }, config), {
                            body: this.safelyStringifyBody(config.body)
                          }),
                          preAPIHook,
                          postAPIHook
                        )
                      ];
                    case 1:
                      result = _b.sent();
                      return [4, this.getResponseJsonOrThrowGeneralError(result)];
                    case 2:
                      jsonBody = _b.sent();
                      return [
                        2,
                        {
                          jsonBody,
                          fetchResponse: result
                        }
                      ];
                  }
                });
              });
            };
            this.fetch = function(url, config, preAPIHook, postAPIHook) {
              return __awaiter(_this, void 0, void 0, function() {
                var headers, _b, requestInit, modifiedUrl, result, reponseForPostAPI;
                return __generator(this, function(_c) {
                  switch (_c.label) {
                    case 0:
                      if (config === void 0) {
                        headers = {};
                      } else {
                        headers = config.headers;
                      }
                      return [
                        4,
                        this.callPreAPIHook({
                          preAPIHook,
                          url,
                          requestInit: __assign(__assign({}, config), {
                            headers: __assign(__assign({}, headers), {
                              "fdi-version": version_1.supported_fdi.join(","),
                              "Content-Type": "application/json",
                              rid: this.recipeId
                            })
                          })
                        })
                      ];
                    case 1:
                      _b = _c.sent(), requestInit = _b.requestInit, modifiedUrl = _b.url;
                      return [4, fetch(modifiedUrl, requestInit)];
                    case 2:
                      result = _c.sent();
                      if (result.status >= 300) {
                        throw result;
                      }
                      if (!(postAPIHook !== void 0)) return [3, 4];
                      reponseForPostAPI = result.clone();
                      return [
                        4,
                        postAPIHook({
                          requestInit,
                          url,
                          fetchResponse: reponseForPostAPI
                        })
                      ];
                    case 3:
                      _c.sent();
                      _c.label = 4;
                    case 4:
                      return [2, result];
                  }
                });
              });
            };
            this.callPreAPIHook = function(context) {
              return __awaiter(_this, void 0, void 0, function() {
                var result;
                return __generator(this, function(_b) {
                  switch (_b.label) {
                    case 0:
                      if (context.preAPIHook === void 0) {
                        return [
                          2,
                          {
                            url: context.url,
                            requestInit: context.requestInit
                          }
                        ];
                      }
                      return [
                        4,
                        context.preAPIHook({
                          url: context.url,
                          requestInit: context.requestInit
                        })
                      ];
                    case 1:
                      result = _b.sent();
                      return [2, result];
                  }
                });
              });
            };
            this.getFullUrl = function(path) {
              var basePath = _this.appInfo.apiBasePath.getAsStringDangerous();
              var normalisedPath = _this.getPath(path);
              return "".concat(_this.appInfo.apiDomain.getAsStringDangerous()).concat(basePath).concat(normalisedPath);
            };
            this.getResponseJsonOrThrowGeneralError = function(response) {
              return __awaiter(_this, void 0, void 0, function() {
                var json, message;
                return __generator(this, function(_b) {
                  switch (_b.label) {
                    case 0:
                      return [4, response.clone().json()];
                    case 1:
                      json = _b.sent();
                      if (json.status === "GENERAL_ERROR") {
                        message = json.message === void 0 ? "No Error Message Provided" : json.message;
                        throw new error_1.default(message);
                      }
                      return [2, json];
                  }
                });
              });
            };
          }
          var _a2;
          _a2 = Querier2;
          Querier2.preparePreAPIHook = function(_b) {
            var recipePreAPIHook = _b.recipePreAPIHook, action = _b.action, options = _b.options, userContext = _b.userContext;
            return function(context) {
              return __awaiter(void 0, void 0, void 0, function() {
                var postRecipeHookContext;
                return __generator(_a2, function(_b2) {
                  switch (_b2.label) {
                    case 0:
                      return [
                        4,
                        recipePreAPIHook(
                          __assign(__assign({}, context), { action, userContext })
                        )
                      ];
                    case 1:
                      postRecipeHookContext = _b2.sent();
                      if (options === void 0 || options.preAPIHook === void 0) {
                        return [2, postRecipeHookContext];
                      }
                      return [
                        2,
                        options.preAPIHook({
                          url: postRecipeHookContext.url,
                          requestInit: postRecipeHookContext.requestInit,
                          userContext
                        })
                      ];
                  }
                });
              });
            };
          };
          Querier2.preparePostAPIHook = function(_b) {
            var recipePostAPIHook = _b.recipePostAPIHook, action = _b.action, userContext = _b.userContext;
            return function(context) {
              return __awaiter(void 0, void 0, void 0, function() {
                return __generator(_a2, function(_b2) {
                  switch (_b2.label) {
                    case 0:
                      return [
                        4,
                        recipePostAPIHook(
                          __assign(__assign({}, context), { userContext, action })
                        )
                      ];
                    case 1:
                      _b2.sent();
                      return [
                        2
                        /*return*/
                      ];
                  }
                });
              });
            };
          };
          return Querier2;
        })()
      );
      exports.default = Querier;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/multitenancy/recipeImplementation.js
  var require_recipeImplementation2 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/multitenancy/recipeImplementation.js"(exports) {
      "use strict";
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.getRecipeImplementation = void 0;
      var querier_1 = require_querier();
      var utils_1 = require_utils2();
      function getRecipeImplementation(recipeImplInput) {
        var querier = new querier_1.default(recipeImplInput.recipeId, recipeImplInput.appInfo);
        return {
          getTenantId: function() {
            var queryParam = (0, utils_1.getQueryParams)("tenantId");
            if ((queryParam === null || queryParam === void 0 ? void 0 : queryParam.trim()) === "") {
              return void 0;
            }
            return queryParam;
          },
          getLoginMethods: function(_a2) {
            var tenantId = _a2.tenantId, options = _a2.options, userContext = _a2.userContext;
            return __awaiter(this, void 0, void 0, function() {
              var queryParams, _b, jsonBody, fetchResponse, firstFactors;
              return __generator(this, function(_c) {
                switch (_c.label) {
                  case 0:
                    queryParams = {};
                    if (recipeImplInput.clientType !== void 0) {
                      queryParams.clientType = recipeImplInput.clientType;
                    }
                    return [
                      4,
                      querier.get(
                        {
                          path: "/<tenantId>/loginmethods",
                          pathParams: {
                            tenantId: tenantId || "public"
                          },
                          queryParams
                        },
                        {},
                        querier_1.default.preparePreAPIHook({
                          recipePreAPIHook: recipeImplInput.preAPIHook,
                          action: "GET_LOGIN_METHODS",
                          options,
                          userContext
                        }),
                        querier_1.default.preparePostAPIHook({
                          recipePostAPIHook: recipeImplInput.postAPIHook,
                          action: "GET_LOGIN_METHODS",
                          userContext
                        })
                      )
                    ];
                  case 1:
                    _b = _c.sent(), jsonBody = _b.jsonBody, fetchResponse = _b.fetchResponse;
                    if (jsonBody.firstFactors === void 0) {
                      firstFactors = [];
                      if (jsonBody.emailPassword.enabled) {
                        firstFactors.push("emailpassword");
                      }
                      if (jsonBody.thirdParty.enabled) {
                        firstFactors.push("thirdparty");
                      }
                      if (jsonBody.passwordless.enabled) {
                        firstFactors.push("otp-email");
                        firstFactors.push("otp-phone");
                        firstFactors.push("link-email");
                        firstFactors.push("link-phone");
                      }
                    } else {
                      firstFactors = jsonBody.firstFactors;
                    }
                    return [
                      2,
                      {
                        status: "OK",
                        thirdParty: {
                          providers: jsonBody.thirdParty.providers
                        },
                        firstFactors,
                        fetchResponse
                      }
                    ];
                }
              });
            });
          }
        };
      }
      exports.default = getRecipeImplementation;
      exports.getRecipeImplementation = getRecipeImplementation;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/authRecipe/index.js
  var require_authRecipe = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/authRecipe/index.js"(exports) {
      "use strict";
      var __extends = exports && exports.__extends || /* @__PURE__ */ (function() {
        var extendStatics = function(d, b) {
          extendStatics = Object.setPrototypeOf || { __proto__: [] } instanceof Array && function(d2, b2) {
            d2.__proto__ = b2;
          } || function(d2, b2) {
            for (var p in b2) if (Object.prototype.hasOwnProperty.call(b2, p)) d2[p] = b2[p];
          };
          return extendStatics(d, b);
        };
        return function(d, b) {
          if (typeof b !== "function" && b !== null)
            throw new TypeError("Class extends value " + String(b) + " is not a constructor or null");
          extendStatics(d, b);
          function __() {
            this.constructor = d;
          }
          d.prototype = b === null ? Object.create(b) : (__.prototype = b.prototype, new __());
        };
      })();
      var __awaiter = exports && exports.__awaiter || function(thisArg, _arguments, P, generator) {
        function adopt(value) {
          return value instanceof P ? value : new P(function(resolve2) {
            resolve2(value);
          });
        }
        return new (P || (P = Promise))(function(resolve2, reject) {
          function fulfilled(value) {
            try {
              step(generator.next(value));
            } catch (e) {
              reject(e);
            }
          }
          function rejected(value) {
            try {
              step(generator["throw"](value));
            } catch (e) {
              reject(e);
            }
          }
          function step(result) {
            result.done ? resolve2(result.value) : adopt(result.value).then(fulfilled, rejected);
          }
          step((generator = generator.apply(thisArg, _arguments || [])).next());
        });
      };
      var __generator = exports && exports.__generator || function(thisArg, body) {
        var _ = {
          label: 0,
          sent: function() {
            if (t[0] & 1) throw t[1];
            return t[1];
          },
          trys: [],
          ops: []
        }, f, y, t, g;
        return g = { next: verb(0), throw: verb(1), return: verb(2) }, typeof Symbol === "function" && (g[Symbol.iterator] = function() {
          return this;
        }), g;
        function verb(n) {
          return function(v) {
            return step([n, v]);
          };
        }
        function step(op) {
          if (f) throw new TypeError("Generator is already executing.");
          while (_)
            try {
              if (f = 1, y && (t = op[0] & 2 ? y["return"] : op[0] ? y["throw"] || ((t = y["return"]) && t.call(y), 0) : y.next) && !(t = t.call(y, op[1])).done)
                return t;
              if (y = 0, t) op = [op[0] & 2, t.value];
              switch (op[0]) {
                case 0:
                case 1:
                  t = op;
                  break;
                case 4:
                  _.label++;
                  return { value: op[1], done: false };
                case 5:
                  _.label++;
                  y = op[1];
                  op = [0];
                  continue;
                case 7:
                  op = _.ops.pop();
                  _.trys.pop();
                  continue;
                default:
                  if (!(t = _.trys, t = t.length > 0 && t[t.length - 1]) && (op[0] === 6 || op[0] === 2)) {
                    _ = 0;
                    continue;
                  }
                  if (op[0] === 3 && (!t || op[1] > t[0] && op[1] < t[3])) {
                    _.label = op[1];
                    break;
                  }
                  if (op[0] === 6 && _.label < t[1]) {
                    _.label = t[1];
                    t = op;
                    break;
                  }
                  if (t && _.label < t[2]) {
                    _.label = t[2];
                    _.ops.push(op);
                    break;
                  }
                  if (t[2]) _.ops.pop();
                  _.trys.pop();
                  continue;
              }
              op = body.call(thisArg, _);
            } catch (e) {
              op = [6, e];
              y = 0;
            } finally {
              f = t = 0;
            }
          if (op[0] & 5) throw op[1];
          return { value: op[0] ? op[1] : void 0, done: true };
        }
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      var recipeModule_1 = require_recipeModule();
      var recipe_1 = require_recipe();
      var AuthRecipe = (
        /** @class */
        (function(_super) {
          __extends(AuthRecipe2, _super);
          function AuthRecipe2(config) {
            var _this = _super.call(this, config) || this;
            _this.signOut = function(input) {
              return __awaiter(_this, void 0, void 0, function() {
                return __generator(this, function(_a2) {
                  switch (_a2.label) {
                    case 0:
                      return [
                        4,
                        recipe_1.default.getInstanceOrThrow().signOut({
                          userContext: input.userContext
                        })
                      ];
                    case 1:
                      return [2, _a2.sent()];
                  }
                });
              });
            };
            return _this;
          }
          return AuthRecipe2;
        })(recipeModule_1.default)
      );
      exports.default = AuthRecipe;
    }
  });

  // node_modules/supertokens-web-js/lib/build/recipe/multitenancy/recipe.js
  var require_recipe2 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/recipe/multitenancy/recipe.js"(exports) {
      "use strict";
      var __extends = exports && exports.__extends || /* @__PURE__ */ (function() {
        var extendStatics = function(d, b) {
          extendStatics = Object.setPrototypeOf || { __proto__: [] } instanceof Array && function(d2, b2) {
            d2.__proto__ = b2;
          } || function(d2, b2) {
            for (var p in b2) if (Object.prototype.hasOwnProperty.call(b2, p)) d2[p] = b2[p];
          };
          return extendStatics(d, b);
        };
        return function(d, b) {
          if (typeof b !== "function" && b !== null)
            throw new TypeError("Class extends value " + String(b) + " is not a constructor or null");
          extendStatics(d, b);
          function __() {
            this.constructor = d;
          }
          d.prototype = b === null ? Object.create(b) : (__.prototype = b.prototype, new __());
        };
      })();
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.Recipe = void 0;
      var utils_1 = require_utils5();
      var supertokens_js_override_1 = require_build();
      var recipeImplementation_1 = require_recipeImplementation2();
      var utils_2 = require_utils2();
      var authRecipe_1 = require_authRecipe();
      var Recipe = (
        /** @class */
        (function(_super) {
          __extends(Recipe2, _super);
          function Recipe2(config) {
            var _this = _super.call(this, (0, utils_1.normaliseUserInput)(config)) || this;
            var builder = new supertokens_js_override_1.default(
              (0, recipeImplementation_1.default)({
                recipeId: _this.config.recipeId,
                appInfo: _this.config.appInfo,
                clientType: _this.config.clientType,
                preAPIHook: _this.config.preAPIHook,
                postAPIHook: _this.config.postAPIHook
              })
            );
            _this.recipeImplementation = builder.override(_this.config.override.functions).build();
            return _this;
          }
          Recipe2.init = function(config) {
            return function(appInfo, clientType, _enableDebugLogs, overrideMaps) {
              Recipe2.instance = new Recipe2(
                __assign(
                  __assign(
                    {},
                    (0, utils_2.applyPlugins)(
                      Recipe2.RECIPE_ID,
                      config,
                      overrideMaps !== null && overrideMaps !== void 0 ? overrideMaps : []
                    )
                  ),
                  { recipeId: Recipe2.RECIPE_ID, appInfo, clientType }
                )
              );
              return Recipe2.instance;
            };
          };
          Recipe2.getInstanceOrThrow = function() {
            if (Recipe2.instance === void 0) {
              var error = "No instance of Multitenancy found. Ensure that 'SuperTokens.init' method has been called.";
              error = (0, utils_2.checkForSSRErrorAndAppendIfNeeded)(error);
              throw Error(error);
            }
            return Recipe2.instance;
          };
          Recipe2.reset = function() {
            if (!(0, utils_2.isTest)()) {
              return;
            }
            Recipe2.instance = void 0;
            return;
          };
          Recipe2.RECIPE_ID = "multitenancy";
          return Recipe2;
        })(authRecipe_1.default)
      );
      exports.Recipe = Recipe;
      exports.default = Recipe;
    }
  });

  // node_modules/supertokens-website/utils/dateProvider/index.js
  var require_dateProvider2 = __commonJS({
    "node_modules/supertokens-website/utils/dateProvider/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_dateProvider());
    }
  });

  // node_modules/supertokens-web-js/lib/build/dateProvider/index.js
  var require_dateProvider3 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/dateProvider/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.DateProviderReference = void 0;
      var dateProvider_1 = require_dateProvider2();
      Object.defineProperty(exports, "DateProviderReference", {
        enumerable: true,
        get: function() {
          return dateProvider_1.DateProviderReference;
        }
      });
    }
  });

  // node_modules/supertokens-web-js/lib/build/versionChecker.js
  var require_versionChecker = __commonJS({
    "node_modules/supertokens-web-js/lib/build/versionChecker.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.isVersionCompatible = void 0;
      var parseVersion = function(version) {
        var match = version.match(/^(\d+)\.(\d+)\.(\d+)(?:-(.+))?$/);
        if (!match) {
          throw new Error("Invalid version format: ".concat(version));
        }
        return {
          major: parseInt(match[1]),
          minor: parseInt(match[2]),
          patch: parseInt(match[3]),
          prerelease: match[4]
        };
      };
      var compareVersions = function(a, b) {
        if (a.major !== b.major) return a.major - b.major;
        if (a.minor !== b.minor) return a.minor - b.minor;
        if (a.patch !== b.patch) return a.patch - b.patch;
        if (a.prerelease && !b.prerelease) return -1;
        if (!a.prerelease && b.prerelease) return 1;
        if (a.prerelease && b.prerelease) {
          return a.prerelease.localeCompare(b.prerelease);
        }
        return 0;
      };
      var satisfiesRange = function(version, range) {
        var parsedVersion = parseVersion(version);
        if (range === version) return true;
        var rangeMatch = range.match(/^([<>=~^]+)\s*(.+)$/);
        if (rangeMatch) {
          var operator = rangeMatch[1];
          var rangeVersion = rangeMatch[2];
          var parsedRangeVersion = parseVersion(rangeVersion);
          var comparison = compareVersions(parsedVersion, parsedRangeVersion);
          switch (operator) {
            case ">=":
              return comparison >= 0;
            case ">":
              return comparison > 0;
            case "<=":
              return comparison <= 0;
            case "<":
              return comparison < 0;
            case "=":
            case "==":
              return comparison === 0;
            case "~":
              return parsedVersion.major === parsedRangeVersion.major && parsedVersion.minor === parsedRangeVersion.minor && parsedVersion.patch >= parsedRangeVersion.patch;
            case "^":
              if (parsedRangeVersion.major === 0) {
                return parsedVersion.major === 0 && parsedVersion.minor === parsedRangeVersion.minor && parsedVersion.patch >= parsedRangeVersion.patch;
              } else {
                return parsedVersion.major === parsedRangeVersion.major && parsedVersion.minor >= parsedRangeVersion.minor;
              }
            default:
              return false;
          }
        }
        var xRangeMatch = range.match(/^(\d+)\.(\d+)\.x$/);
        if (xRangeMatch) {
          return parsedVersion.major === parseInt(xRangeMatch[1], 10) && parsedVersion.minor === parseInt(xRangeMatch[2], 10);
        }
        var wildcardMatch = range.match(/^(\d+)\.x$/);
        if (wildcardMatch) {
          return parsedVersion.major === parseInt(wildcardMatch[1], 10);
        }
        var exactRangeVersion = parseVersion(range);
        return compareVersions(parsedVersion, exactRangeVersion) === 0;
      };
      var isVersionCompatible = function(currentVersion, constraints) {
        var constraintArray = Array.isArray(constraints) ? constraints : [constraints];
        for (var _i = 0, constraintArray_1 = constraintArray; _i < constraintArray_1.length; _i++) {
          var constraint = constraintArray_1[_i];
          if (satisfiesRange(currentVersion, constraint)) {
            return true;
          }
        }
        return false;
      };
      exports.isVersionCompatible = isVersionCompatible;
    }
  });

  // node_modules/supertokens-web-js/lib/build/supertokens.js
  var require_supertokens = __commonJS({
    "node_modules/supertokens-web-js/lib/build/supertokens.js"(exports) {
      "use strict";
      var __assign = exports && exports.__assign || function() {
        __assign = Object.assign || function(t) {
          for (var s, i = 1, n = arguments.length; i < n; i++) {
            s = arguments[i];
            for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p)) t[p] = s[p];
          }
          return t;
        };
        return __assign.apply(this, arguments);
      };
      var __rest = exports && exports.__rest || function(s, e) {
        var t = {};
        for (var p in s) if (Object.prototype.hasOwnProperty.call(s, p) && e.indexOf(p) < 0) t[p] = s[p];
        if (s != null && typeof Object.getOwnPropertySymbols === "function")
          for (var i = 0, p = Object.getOwnPropertySymbols(s); i < p.length; i++) {
            if (e.indexOf(p[i]) < 0 && Object.prototype.propertyIsEnumerable.call(s, p[i])) t[p[i]] = s[p[i]];
          }
        return t;
      };
      Object.defineProperty(exports, "__esModule", { value: true });
      var utils_1 = require_utils2();
      var cookieHandler_1 = require_cookieHandler3();
      var windowHandler_1 = require_windowHandler3();
      var postSuperTokensInitCallbacks_1 = require_postSuperTokensInitCallbacks();
      var recipe_1 = require_recipe2();
      var dateProvider_1 = require_dateProvider3();
      var version_1 = require_version2();
      var versionChecker_1 = require_versionChecker();
      var SuperTokens2 = (
        /** @class */
        (function() {
          function SuperTokens3(config) {
            var _this = this;
            var _a2;
            this.recipeList = [];
            this.pluginList = [];
            this.appInfo = (0, utils_1.normaliseInputAppInfoOrThrowError)(config.appInfo);
            if (config.recipeList === void 0 || config.recipeList.length === 0) {
              throw new Error(
                "Please provide at least one recipe to the supertokens.init function call. See https://supertokens.io/docs/emailpassword/quick-setup/frontend"
              );
            }
            var finalPluginList = [];
            if ((_a2 = config.experimental) === null || _a2 === void 0 ? void 0 : _a2.plugins) {
              for (var _i = 0, _b = config.experimental.plugins; _i < _b.length; _i++) {
                var plugin = _b[_i];
                if (plugin.compatibleWebJSSDKVersions) {
                  var versionCheck = (0, versionChecker_1.isVersionCompatible)(
                    version_1.package_version,
                    plugin.compatibleWebJSSDKVersions
                  );
                  if (!versionCheck) {
                    throw new Error(
                      "Incompatible SDK version for plugin ".concat(plugin.id, '. Version "').concat(version_1.package_version, '" not found in compatible versions: ').concat(JSON.stringify(plugin.compatibleWebJSSDKVersions))
                    );
                  }
                }
                if (plugin.dependencies) {
                  var result = plugin.dependencies(
                    (0, utils_1.getPublicConfig)(__assign(__assign({}, config), { appInfo: this.appInfo })),
                    finalPluginList.map(utils_1.getPublicPlugin),
                    version_1.package_version
                  );
                  if (result.status === "ERROR") {
                    throw new Error(result.message);
                  }
                  if (result.pluginsToAdd) {
                    finalPluginList.push.apply(finalPluginList, result.pluginsToAdd);
                  }
                }
                finalPluginList.push(plugin);
              }
            }
            var duplicatePluginIds = finalPluginList.filter(function(plugin2, index) {
              return finalPluginList.some(function(elem, idx) {
                return elem.id === plugin2.id && idx !== index;
              });
            });
            if (duplicatePluginIds.length > 0) {
              throw new Error(
                "Duplicate plugin IDs: ".concat(
                  duplicatePluginIds.map(function(plugin2) {
                    return plugin2.id;
                  }).join(", ")
                )
              );
            }
            this.pluginList = finalPluginList.map(utils_1.getPublicPlugin);
            var _loop_1 = function(pluginIndex2) {
              var plugin2 = finalPluginList[pluginIndex2];
              if (plugin2.config) {
                var _c = plugin2.config(
                  (0, utils_1.getPublicConfig)(__assign(__assign({}, config), { appInfo: this_1.appInfo }))
                ) || {}, appInfo = _c.appInfo, pluginConfig = __rest(_c, ["appInfo"]);
                config = __assign(__assign({}, config), pluginConfig);
              }
              var pluginInit = finalPluginList[pluginIndex2].init;
              if (pluginInit) {
                postSuperTokensInitCallbacks_1.PostSuperTokensInitCallbacks.addPostInitCallback(function() {
                  pluginInit(
                    (0, utils_1.getPublicConfig)(__assign(__assign({}, config), { appInfo: _this.appInfo })),
                    _this.pluginList,
                    version_1.package_version
                  );
                  _this.pluginList[pluginIndex2].initialized = true;
                });
              }
            };
            var this_1 = this;
            for (var pluginIndex = 0; pluginIndex < this.pluginList.length; pluginIndex += 1) {
              _loop_1(pluginIndex);
            }
            var overrideMaps = finalPluginList.filter(function(p) {
              return p.overrideMap !== void 0;
            }).map(function(p) {
              return p.overrideMap;
            });
            var enableDebugLogs = false;
            if (config.enableDebugLogs !== void 0) {
              enableDebugLogs = config.enableDebugLogs;
            }
            var multitenancyFound = false;
            this.recipeList = config.recipeList.map(function(recipe) {
              var recipeInstance = recipe(_this.appInfo, config.clientType, enableDebugLogs, overrideMaps);
              if (recipeInstance.config.recipeId === recipe_1.Recipe.RECIPE_ID) {
                multitenancyFound = true;
              }
              return recipeInstance;
            });
            if (!multitenancyFound) {
              this.recipeList.push(
                recipe_1.Recipe.init()(this.appInfo, config.clientType, enableDebugLogs, overrideMaps)
              );
            }
          }
          SuperTokens3.init = function(config) {
            cookieHandler_1.CookieHandlerReference.init(config.cookieHandler);
            windowHandler_1.WindowHandlerReference.init(config.windowHandler);
            dateProvider_1.DateProviderReference.init(config.dateProvider);
            if (SuperTokens3.instance !== void 0) {
              console.warn("SuperTokens was already initialized");
              return;
            }
            SuperTokens3.instance = new SuperTokens3(config);
            postSuperTokensInitCallbacks_1.PostSuperTokensInitCallbacks.runPostInitCallbacks();
          };
          SuperTokens3.getInstanceOrThrow = function() {
            if (SuperTokens3.instance === void 0) {
              var error = "SuperTokens must be initialized before calling this method.";
              error = (0, utils_1.checkForSSRErrorAndAppendIfNeeded)(error);
              throw new Error(error);
            }
            return SuperTokens3.instance;
          };
          SuperTokens3.reset = function() {
            if (!(0, utils_1.isTest)()) {
              console.warn("Calling reset() is only supported during testing");
              return;
            }
            recipe_1.Recipe.reset();
            SuperTokens3.instance = void 0;
            return;
          };
          return SuperTokens3;
        })()
      );
      exports.default = SuperTokens2;
    }
  });

  // node_modules/supertokens-web-js/lib/build/index.js
  var require_build3 = __commonJS({
    "node_modules/supertokens-web-js/lib/build/index.js"(exports) {
      "use strict";
      Object.defineProperty(exports, "__esModule", { value: true });
      exports.init = void 0;
      var supertokens_1 = require_supertokens();
      var SuperTokensAPIWrapper = (
        /** @class */
        (function() {
          function SuperTokensAPIWrapper2() {
          }
          SuperTokensAPIWrapper2.init = function(config) {
            supertokens_1.default.init(config);
          };
          return SuperTokensAPIWrapper2;
        })()
      );
      exports.default = SuperTokensAPIWrapper;
      exports.init = SuperTokensAPIWrapper.init;
    }
  });

  // node_modules/supertokens-web-js/index.js
  var require_supertokens_web_js = __commonJS({
    "node_modules/supertokens-web-js/index.js"(exports) {
      "use strict";
      function __export2(m) {
        for (var p in m) if (!exports.hasOwnProperty(p)) exports[p] = m[p];
      }
      exports.__esModule = true;
      __export2(require_build3());
    }
  });

  // src/browser.ts
  var browser_exports = {};
  __export(browser_exports, {
    ApiError: () => ApiError,
    AuthManager: () => AuthManager,
    ConnectionRequiredError: () => ConnectionRequiredError,
    LEMMA_APP_THEME_MESSAGE_TYPE: () => LEMMA_APP_THEME_MESSAGE_TYPE,
    LEMMA_COMPOSE_MESSAGE_TYPE: () => LEMMA_COMPOSE_MESSAGE_TYPE,
    LEMMA_COMPOSE_RESULT_MESSAGE_TYPE: () => LEMMA_COMPOSE_RESULT_MESSAGE_TYPE,
    LEMMA_LOCATION_MESSAGE_TYPE: () => LEMMA_LOCATION_MESSAGE_TYPE,
    LEMMA_OPEN_MESSAGE_TYPE: () => LEMMA_OPEN_MESSAGE_TYPE,
    LEMMA_OPEN_RESULT_MESSAGE_TYPE: () => LEMMA_OPEN_RESULT_MESSAGE_TYPE,
    LEMMA_THEME_EVENT: () => LEMMA_THEME_EVENT,
    LemmaClient: () => LemmaClient,
    POD_DEFAULT_AGENT_SELECTOR: () => POD_DEFAULT_AGENT_SELECTOR,
    applyLemmaHostTheme: () => applyLemmaHostTheme,
    buildAuthUrl: () => buildAuthUrl,
    buildFederatedLogoutUrl: () => buildFederatedLogoutUrl,
    canComposeInConversation: () => canComposeInConversation,
    clearTestingToken: () => clearTestingToken,
    composeInConversation: () => composeInConversation,
    currentAppPath: () => currentAppPath,
    getLemmaHostTheme: () => getLemmaHostTheme,
    getTestingToken: () => getTestingToken,
    isConnectionRequiredError: () => isConnectionRequiredError,
    isEmbeddedInHost: () => isEmbeddedInHost,
    isFramedByHost: () => isFramedByHost,
    moveAppTo: () => moveAppTo,
    openApp: () => openApp,
    resolveSafeRedirectUri: () => resolveSafeRedirectUri,
    setTestingToken: () => setTestingToken,
    startAppAccess: () => startAppAccess,
    subscribeLemmaHostTheme: () => subscribeLemmaHostTheme,
    watchAppPath: () => watchAppPath
  });

  // src/config.ts
  var DEFAULT_API_URL = "https://api.lemma.work";
  var DEFAULT_AUTH_URL = "https://lemma.work/auth";
  function fromEnv(key) {
    var _a2, _b, _c;
    try {
      const meta = void 0;
      if (meta) {
        const value = (_b = (_a2 = meta[`VITE_LEMMA_${key}`]) != null ? _a2 : meta[`REACT_APP_LEMMA_${key}`]) != null ? _b : meta[`LEMMA_${key}`];
        if (value) {
          return value;
        }
      }
    } catch {
    }
    try {
      const env = (_c = globalThis.process) == null ? void 0 : _c.env;
      if (env) {
        return env[`LEMMA_${key}`] || void 0;
      }
    } catch {
    }
    return void 0;
  }
  var warned = /* @__PURE__ */ new Set();
  function warnOnce(key, message) {
    if (warned.has(key)) {
      return;
    }
    warned.add(key);
    console.warn(`lemma-sdk: ${message}`);
  }
  function apiUrlFromEnv() {
    const baseUrl = fromEnv("BASE_URL");
    if (baseUrl) {
      return baseUrl;
    }
    const legacy = fromEnv("API_URL");
    if (legacy) {
      warnOnce(
        "API_URL",
        "LEMMA_API_URL is deprecated; rename it to LEMMA_BASE_URL, the name the CLI and the Python SDK use."
      );
    }
    return legacy;
  }
  function windowConfig() {
    if (typeof window !== "undefined" && window.__LEMMA_CONFIG__) {
      return window.__LEMMA_CONFIG__;
    }
    return {};
  }
  function resolveConfig(overrides = {}) {
    var _a2, _b, _c, _d, _e, _f, _g, _h, _i, _j, _k, _l, _m, _n;
    const win = windowConfig();
    const configuredApiUrl = (_b = (_a2 = overrides.apiUrl) != null ? _a2 : win.apiUrl) != null ? _b : apiUrlFromEnv();
    if (!configuredApiUrl && typeof window === "undefined") {
      warnOnce(
        "BASE_URL",
        `no API URL configured, using ${DEFAULT_API_URL}. Set LEMMA_BASE_URL or pass apiUrl to point elsewhere.`
      );
    }
    const apiUrl = configuredApiUrl != null ? configuredApiUrl : DEFAULT_API_URL;
    const authUrl = (_e = (_d = (_c = overrides.authUrl) != null ? _c : win.authUrl) != null ? _d : fromEnv("AUTH_URL")) != null ? _e : DEFAULT_AUTH_URL;
    const podId = (_g = (_f = overrides.podId) != null ? _f : win.podId) != null ? _g : fromEnv("POD_ID");
    const token = (_h = overrides.token) != null ? _h : fromEnv("TOKEN");
    return {
      apiUrl: apiUrl.replace(/\/$/, ""),
      authUrl: authUrl.replace(/\/$/, ""),
      podId,
      token,
      tokenSource: overrides.tokenSource,
      app: (_i = overrides.app) != null ? _i : win.app,
      timeoutMs: (_j = overrides.timeoutMs) != null ? _j : win.timeoutMs,
      maxRetries: (_k = overrides.maxRetries) != null ? _k : win.maxRetries,
      client: (_l = overrides.client) != null ? _l : win.client,
      appId: (_m = overrides.appId) != null ? _m : win.appId,
      webWidgets: (_n = overrides.webWidgets) != null ? _n : win.webWidgets
    };
  }

  // src/auth.ts
  var import_session2 = __toESM(require_session2(), 1);

  // src/supertokens.ts
  var import_supertokens_web_js = __toESM(require_supertokens_web_js(), 1);
  var import_session = __toESM(require_session2(), 1);

  // src/refresh-breaker.ts
  var RefreshSuspendedError = class extends Error {
    constructor(retryAt) {
      super("Session refresh is paused after repeated failures.");
      __publicField(this, "retryAt");
      this.name = "RefreshSuspendedError";
      this.retryAt = retryAt;
    }
  };
  function createRefreshBreaker(options = {}) {
    var _a2, _b, _c, _d, _e, _f;
    const budget = (_a2 = options.budget) != null ? _a2 : 4;
    const windowMs = (_b = options.windowMs) != null ? _b : 6e4;
    const cooldownMs = (_c = options.cooldownMs) != null ? _c : 3e4;
    const maxCooldownMs = (_d = options.maxCooldownMs) != null ? _d : 5 * 6e4;
    const forgetAfterMs = (_e = options.forgetAfterMs) != null ? _e : 10 * 6e4;
    const now = (_f = options.now) != null ? _f : Date.now;
    let attempts = [];
    let until = 0;
    let strikes = 0;
    let lastTrip = -Infinity;
    return {
      admit() {
        var _a3;
        const at = now();
        if (at < until) throw new RefreshSuspendedError(until);
        if (at - lastTrip > forgetAfterMs) strikes = 0;
        attempts = attempts.filter((when) => at - when < windowMs);
        if (attempts.length >= budget) {
          until = at + Math.min(maxCooldownMs, cooldownMs * 2 ** strikes);
          strikes += 1;
          lastTrip = at;
          attempts = [];
          (_a3 = options.onTrip) == null ? void 0 : _a3.call(options, until);
          throw new RefreshSuspendedError(until);
        }
        attempts.push(at);
      },
      suspendedUntil() {
        return now() < until ? until : null;
      }
    };
  }

  // src/supertokens.ts
  var APP_NAME = "Lemma";
  var SESSION_API_SUFFIX = "/st/auth";
  var initializedSignature = null;
  var unauthorisedListeners = /* @__PURE__ */ new Set();
  var refreshBreaker = createRefreshBreaker({
    onTrip: () => unauthorisedListeners.forEach((listener) => listener())
  });
  function normalizePath(pathname) {
    const trimmed = pathname.trim();
    if (!trimmed || trimmed === "/") {
      return "";
    }
    const withLeadingSlash = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
    return withLeadingSlash.endsWith("/") ? withLeadingSlash.slice(0, -1) : withLeadingSlash;
  }
  function isPublicApiPath(url, apiPrefix) {
    let pathname;
    try {
      const base = typeof window === "undefined" ? "http://localhost" : window.location.href;
      pathname = new URL(url, base).pathname;
    } catch {
      return false;
    }
    return pathname.startsWith("/public/") || apiPrefix !== "" && pathname.startsWith(`${apiPrefix}/public/`);
  }
  function resolveApiBase(apiUrl) {
    if (typeof window === "undefined") {
      throw new Error("Cookie session support requires a browser environment.");
    }
    if (/^https?:\/\//.test(apiUrl)) {
      const url = new URL(apiUrl);
      const apiPrefix2 = normalizePath(url.pathname);
      return {
        apiDomain: url.origin,
        apiBasePath: `${apiPrefix2}${SESSION_API_SUFFIX}` || SESSION_API_SUFFIX
      };
    }
    const apiPrefix = normalizePath(apiUrl);
    return {
      apiDomain: window.location.origin,
      apiBasePath: `${apiPrefix}${SESSION_API_SUFFIX}` || SESSION_API_SUFFIX
    };
  }
  function ensureCookieSessionSupport(apiUrl, onUnauthorised) {
    if (typeof window === "undefined") {
      return;
    }
    if (onUnauthorised) {
      unauthorisedListeners.add(onUnauthorised);
    }
    const { apiDomain, apiBasePath } = resolveApiBase(apiUrl);
    const apiPrefix = apiBasePath.slice(0, -SESSION_API_SUFFIX.length);
    const signature = `${apiDomain}${apiBasePath}`;
    if (initializedSignature === signature) {
      return;
    }
    if (initializedSignature !== null && initializedSignature !== signature) {
      console.warn(
        `[lemma] SuperTokens was already initialised for ${initializedSignature}; continuing with the existing session config.`
      );
      return;
    }
    import_supertokens_web_js.default.init({
      appInfo: {
        appName: APP_NAME,
        apiDomain,
        apiBasePath
      },
      recipeList: [
        import_session.default.init({
          tokenTransferMethod: "cookie",
          /**
           * How many times one request may be refreshed-and-retried before the
           * session is called unusable. The library default is 10.
           *
           * This is the init the workspace and every pod app actually run --
           * `LemmaAuth` constructs it -- while the ceiling that was set to 2 sits
           * on the auth portal's own `SuperTokens.init`, which only the `/auth`
           * routes reach. So the pages that make the most requests were the ones
           * still retrying ten times each.
           *
           * That is the amplifier, not the cause: a refresh can answer 500
           * forever when a browser holds two session cookies from a
           * cookie-domain change, and at ten attempts per request across the
           * queries a workspace screen makes, one install logged 30 refusals and
           * 17 500s before anyone looked.
           *
           * Three rather than two, and the extra one is not slack. An install
           * migrating off duplicate cookies spends both: the first refresh comes
           * back carrying only the clearing cookies and no new tokens, and the
           * second does the real refresh. At two, anything that consumes a third
           * -- a second tab racing the refresh lock, an access token expiring in
           * flight -- hits the ceiling, which the frontend reads as an
           * unrepairable session and signs the user out. The ceiling exists to
           * stop a session that cannot be repaired being hammered, not to fail
           * the one case it was raised for.
           */
          maxRetryAttemptsForSessionRefresh: 3,
          /* Thrown inside SuperTokens' refresh `try`, so a refused refresh never
             reaches the network and fails only the request that asked for it. */
          preAPIHook: async (context) => {
            if (context.action === "REFRESH_SESSION") refreshBreaker.admit();
            return context;
          },
          onHandleEvent: (event) => {
            if (event.action === "UNAUTHORISED") {
              unauthorisedListeners.forEach((listener) => listener());
            }
          },
          override: {
            functions: (original) => ({
              ...original,
              shouldDoInterceptionBasedOnUrl: (url, domain, backendDomain) => !isPublicApiPath(url, apiPrefix) && original.shouldDoInterceptionBasedOnUrl(url, domain, backendDomain)
            })
          }
        })
      ]
    });
    initializedSignature = signature;
  }

  // src/embedded.ts
  var EMBED_PARAM = "lemma_embed";
  var EMBED_VALUE = "mcp";
  var TOKEN_REQUEST = "lemma:token-request";
  var TOKEN_MESSAGE = "lemma:token";
  var ACCESS_REQUEST = "lemma:app-access-request";
  var ACCESS_MESSAGE = "lemma:app-access";
  var REMEMBERED_KEY = "lemma:embedded";
  var ANSWER_TIMEOUT_MS = 2e4;
  var RENEW_BEFORE_MS = 6e4;
  var RENEW_AT_MOST_EVERY_MS = 6e4;
  var TOO_SHORT_TO_TIME_MS = 1e4;
  function isEmbeddedInHost() {
    if (typeof window === "undefined" || window.parent === window) return false;
    let marked = false;
    try {
      marked = new URL(window.location.href).searchParams.get(EMBED_PARAM) === EMBED_VALUE;
    } catch {
      marked = false;
    }
    try {
      if (marked) window.sessionStorage.setItem(REMEMBERED_KEY, "1");
      else marked = window.sessionStorage.getItem(REMEMBERED_KEY) === "1";
    } catch {
    }
    return marked;
  }
  var HostRefusedError = class extends Error {
  };
  var asked = 0;
  function askHost(requestType, answerType) {
    const id = `${requestType}:${Date.now().toString(36)}:${(asked++).toString(36)}`;
    return new Promise((resolve2, reject) => {
      const timer = setTimeout(() => {
        window.removeEventListener("message", listen);
        reject(new Error("The Lemma view did not answer"));
      }, ANSWER_TIMEOUT_MS);
      function listen(event) {
        if (event.source !== window.parent) return;
        const data = event.data;
        if (!data || data.type !== answerType || data.id !== id) return;
        clearTimeout(timer);
        window.removeEventListener("message", listen);
        if (typeof data.error === "string") reject(new HostRefusedError(data.error));
        else resolve2(data);
      }
      window.addEventListener("message", listen);
      window.parent.postMessage({ type: requestType, id }, "*");
    });
  }
  var EmbeddedCredentials = class {
    constructor() {
      __publicField(this, "token", null);
      __publicField(this, "expiresAt", Number.NaN);
      __publicField(this, "renewing", null);
      __publicField(this, "timer");
    }
    current() {
      return this.token;
    }
    /** The token, asking the view for the first one. */
    ready() {
      return this.token ? Promise.resolve(this.token) : this.renew();
    }
    /** A fresh token. Callers asking at once share one question. */
    renew() {
      if (!this.renewing) {
        this.renewing = askHost(TOKEN_REQUEST, TOKEN_MESSAGE).then((answer) => {
          if (typeof answer.token !== "string" || !answer.token) {
            throw new Error("The Lemma view sent no token");
          }
          this.token = answer.token;
          this.expiresAt = typeof answer.expiresAt === "string" ? Date.parse(answer.expiresAt) : Number.NaN;
          this.renewBeforeExpiry();
          return answer.token;
        }).finally(() => {
          this.renewing = null;
        });
      }
      return this.renewing;
    }
    renewBeforeExpiry() {
      clearTimeout(this.timer);
      if (!Number.isFinite(this.expiresAt)) return;
      const left = this.expiresAt - Date.now();
      const wait = left < TOO_SHORT_TO_TIME_MS ? RENEW_AT_MOST_EVERY_MS : Math.max(Math.min(RENEW_AT_MOST_EVERY_MS, left / 2), left - RENEW_BEFORE_MS);
      this.timer = setTimeout(() => {
        this.renew().catch(() => void 0);
      }, wait);
    }
  };
  async function askHostForAppAccess() {
    const answer = await askHost(ACCESS_REQUEST, ACCESS_MESSAGE);
    if (typeof answer.ticket !== "string" || !answer.ticket) {
      throw new Error("The Lemma view sent no ticket");
    }
    return answer.ticket;
  }

  // src/reachability.ts
  function isUnreachableStatus(status) {
    return status >= 500 || status === 429 || status === 408 || status === 0;
  }
  function refreshFailureKind(error) {
    if (!error || typeof error !== "object") return "absent";
    const candidate = error;
    const status = typeof candidate.status === "number" ? candidate.status : candidate.statusCode;
    if (typeof status === "number") return isUnreachableStatus(status) ? "unreachable" : "absent";
    return error instanceof TypeError || candidate.name === "TypeError" || candidate.name === "NetworkError" ? "unreachable" : "absent";
  }
  var PROBE_TIMEOUT_MS = 1e4;
  async function probeReachable(apiUrl, fetchImpl = fetch) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
    try {
      const response = await fetchImpl(`${apiUrl.replace(/\/$/, "")}/health/live`, {
        method: "GET",
        credentials: "omit",
        cache: "no-store",
        signal: controller.signal
      });
      return !isUnreachableStatus(response.status);
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  // src/dev-token.ts
  var DEV_TOKEN_PATH = "/__lemma/dev-token";
  var STORAGE_KEY = "lemma_token";
  function devTokenSource(path = DEV_TOKEN_PATH, options = {}) {
    var _a2;
    let token = (_a2 = options.initialToken) != null ? _a2 : readStoredToken();
    return {
      async current() {
        return token;
      },
      async renew() {
        const response = await fetch(path, { cache: "no-store", credentials: "same-origin" });
        if (!response.ok) {
          throw new Error(
            `The dev server could not get a token (${response.status}); run \`lemma auth login\`.`
          );
        }
        token = (await response.text()).trim();
        try {
          localStorage.setItem(STORAGE_KEY, token);
        } catch {
        }
        return token;
      }
    };
  }
  function detectDevTokenSource(initialToken) {
    if (typeof window === "undefined") return null;
    const path = window.__LEMMA_DEV_TOKEN_PATH__;
    if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//")) return null;
    return devTokenSource(path, { initialToken });
  }
  function readStoredToken() {
    var _a2;
    try {
      return (_a2 = localStorage.getItem(STORAGE_KEY)) != null ? _a2 : "";
    } catch {
      return "";
    }
  }

  // src/auth.ts
  var DEFAULT_BLOCKED_REDIRECT_PATHS = ["/login", "/signup", "/auth"];
  var SUPERTOKENS_FRONTEND_MARKER_KEYS = [
    "sFrontToken",
    "st-last-access-token-update",
    "sIRTFrontend",
    "sAntiCsrf",
    "st-access-token",
    "st-refresh-token"
  ];
  var LOCALSTORAGE_TOKEN_KEY = "lemma_token";
  var memoryToken = null;
  function readStorageToken() {
    if (typeof window === "undefined") return memoryToken;
    try {
      return localStorage.getItem(LOCALSTORAGE_TOKEN_KEY);
    } catch {
      return null;
    }
  }
  function writeStorageToken(token) {
    if (typeof window === "undefined") {
      memoryToken = token;
      return;
    }
    try {
      localStorage.setItem(LOCALSTORAGE_TOKEN_KEY, token);
    } catch {
    }
  }
  function removeStorageToken() {
    if (typeof window === "undefined") {
      memoryToken = null;
      return;
    }
    try {
      localStorage.removeItem(LOCALSTORAGE_TOKEN_KEY);
    } catch {
    }
  }
  function setTestingToken(token) {
    writeStorageToken(token);
  }
  function getTestingToken() {
    return readStorageToken();
  }
  function clearTestingToken() {
    removeStorageToken();
  }
  function detectInjectedToken() {
    return readStorageToken();
  }
  function normalizePath2(path) {
    const trimmed = path.trim();
    if (!trimmed) return "/";
    if (trimmed === "/") return "/";
    const withLeadingSlash = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
    return withLeadingSlash.endsWith("/") ? withLeadingSlash.slice(0, -1) : withLeadingSlash;
  }
  function resolveAuthPath(basePath, path) {
    const normalizedBase = normalizePath2(basePath);
    if (!path || !path.trim()) {
      return normalizedBase;
    }
    const segment = path.trim().replace(/^\/+/, "");
    if (!segment) {
      return normalizedBase;
    }
    return `${normalizedBase}/${segment}`.replace(/\/{2,}/g, "/");
  }
  function isBlockedLocalPath(pathname, blockedPaths) {
    const normalizedPathname = normalizePath2(pathname);
    return blockedPaths.some((rawBlockedPath) => {
      const blockedPath = normalizePath2(rawBlockedPath);
      return normalizedPathname === blockedPath || normalizedPathname.startsWith(`${blockedPath}/`);
    });
  }
  function normalizeOrigin(rawOrigin) {
    const parsed = new URL(rawOrigin);
    return parsed.origin;
  }
  function normalizeHostnameSuffix(rawSuffix) {
    return rawSuffix.trim().replace(/^\.+/, "").toLowerCase();
  }
  function isLoopbackHost(hostname) {
    const normalized = hostname.toLowerCase().replace(/^\[/, "").replace(/\]$/, "");
    return normalized === "localhost" || normalized === "127.0.0.1" || normalized === "::1";
  }
  function isAllowedRedirectOrigin(parsed, siteOrigin, options) {
    var _a2, _b;
    if (parsed.origin === siteOrigin) {
      return true;
    }
    if (options.allowLoopback && isLoopbackHost(parsed.hostname)) {
      return true;
    }
    for (const allowedOrigin of (_a2 = options.allowedOrigins) != null ? _a2 : []) {
      try {
        if (normalizeOrigin(allowedOrigin) === parsed.origin) {
          return true;
        }
      } catch {
      }
    }
    const hostname = parsed.hostname.toLowerCase();
    const siteProtocol = new URL(siteOrigin).protocol;
    return ((_b = options.allowedOriginSuffixes) != null ? _b : []).some((rawSuffix) => {
      const suffix = normalizeHostnameSuffix(rawSuffix);
      const hostnameMatches = Boolean(suffix) && (hostname === suffix || hostname.endsWith(`.${suffix}`));
      return hostnameMatches && (siteProtocol !== "https:" || parsed.protocol === "https:");
    });
  }
  function resolveFallbackRedirectUri(rawFallback, siteOrigin, blockedPaths) {
    const rootFallback = new URL("/", siteOrigin).toString();
    try {
      const parsed = new URL(rawFallback, siteOrigin);
      if (parsed.origin !== siteOrigin || !["http:", "https:"].includes(parsed.protocol)) {
        return rootFallback;
      }
      if (isBlockedLocalPath(parsed.pathname, blockedPaths)) {
        return rootFallback;
      }
      return parsed.toString();
    } catch {
      return rootFallback;
    }
  }
  function buildAuthUrl(authUrl, options = {}) {
    var _a2;
    const url = new URL(authUrl);
    url.pathname = resolveAuthPath(url.pathname, options.path);
    for (const [key, value] of Object.entries((_a2 = options.params) != null ? _a2 : {})) {
      if (value === null || value === void 0) continue;
      if (Array.isArray(value)) {
        url.searchParams.delete(key);
        for (const item of value) {
          url.searchParams.append(key, String(item));
        }
        continue;
      }
      url.searchParams.set(key, String(value));
    }
    if (options.mode === "signup") {
      url.searchParams.set("show", "signup");
    }
    if (options.redirectUri && options.redirectUri.trim()) {
      url.searchParams.set("redirect_uri", options.redirectUri);
    }
    return url.toString();
  }
  function buildFederatedLogoutUrl(authUrl, options = {}) {
    var _a2, _b, _c;
    const url = new URL(authUrl);
    url.pathname = resolveAuthPath(url.pathname, (_a2 = options.path) != null ? _a2 : "logout");
    for (const [key, value] of Object.entries((_b = options.params) != null ? _b : {})) {
      if (value === null || value === void 0) continue;
      if (Array.isArray(value)) {
        url.searchParams.delete(key);
        for (const item of value) {
          url.searchParams.append(key, String(item));
        }
        continue;
      }
      url.searchParams.set(key, String(value));
    }
    if (options.redirectUri && options.redirectUri.trim()) {
      url.searchParams.set((_c = options.redirectParam) != null ? _c : "redirect_uri", options.redirectUri);
    }
    return url.toString();
  }
  function resolveSafeRedirectUri(rawValue, options) {
    var _a2, _b;
    const siteOrigin = normalizeOrigin(options.siteOrigin);
    const blockedPaths = (_a2 = options.blockedPaths) != null ? _a2 : DEFAULT_BLOCKED_REDIRECT_PATHS;
    const fallbackTarget = (_b = options.fallback) != null ? _b : "/";
    const fallback = resolveFallbackRedirectUri(fallbackTarget, siteOrigin, blockedPaths);
    if (!rawValue || !rawValue.trim()) {
      return fallback;
    }
    try {
      const parsed = new URL(rawValue, siteOrigin);
      if (!["http:", "https:"].includes(parsed.protocol)) {
        return fallback;
      }
      if (!isAllowedRedirectOrigin(parsed, siteOrigin, options)) {
        return fallback;
      }
      if (parsed.origin === siteOrigin && isBlockedLocalPath(parsed.pathname, blockedPaths)) {
        return fallback;
      }
      return parsed.toString();
    } catch {
      return fallback;
    }
  }
  function toHeaderRecord(headers) {
    if (!headers) return {};
    if (typeof Headers !== "undefined" && headers instanceof Headers) {
      const result = {};
      headers.forEach((value, key) => {
        result[key] = value;
      });
      return result;
    }
    if (Array.isArray(headers)) {
      return Object.fromEntries(headers);
    }
    return { ...headers };
  }
  function setHeader(headers, name, value) {
    const existingName = Object.keys(headers).find((key) => key.toLowerCase() === name.toLowerCase());
    headers[existingName != null ? existingName : name] = value;
  }
  function hasHeader(headers, name) {
    return Object.keys(headers).some((key) => key.toLowerCase() === name.toLowerCase());
  }
  var UPDATE_MARKER_COOKIE = "st-last-access-token-update";
  var FRONT_TOKEN_COOKIE = "sFrontToken";
  function hasCookie(name) {
    return document.cookie.split(";").some((part) => part.trim().startsWith(`${name}=`));
  }
  function isHalfCleared() {
    if (typeof document === "undefined") return false;
    try {
      return hasCookie(UPDATE_MARKER_COOKIE) && !hasCookie(FRONT_TOKEN_COOKIE);
    } catch {
      return false;
    }
  }
  function dropUpdateMarker() {
    document.cookie = `${UPDATE_MARKER_COOKIE}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  }
  function cameFromThisSite(authUrl) {
    try {
      const here = window.location.origin;
      const portal = new URL(authUrl, window.location.href).origin;
      if (here === portal) return false;
      const from = document.referrer ? new URL(document.referrer).origin : "";
      return from === portal || from === here;
    } catch {
      return false;
    }
  }
  var CHECK_TIMEOUT_MS = 3e4;
  var markerRecoveryTried = false;
  var AuthManager = class {
    /**
     * @param token A credential to present as `Authorization: Bearer`. Supplying
     *   it is the supported way to authenticate outside a browser, where there
     *   is no session cookie and no `localStorage`. It wins over a token set
     *   through `setTestingToken`, because it was passed for this client rather
     *   than left lying in shared state.
     * @param tokenSource The current token and a renewed one, for a caller that
     *   refreshes its own session (`LemmaConfig.tokenSource`). Only with `token`.
     *   Without one, a page served by `lemmaDevAuth` under `vite dev` renews
     *   from its dev server.
     */
    constructor(apiUrl, authUrl, token, tokenSource) {
      __publicField(this, "apiUrl");
      __publicField(this, "authUrl");
      __publicField(this, "injectedToken");
      /** Where a token-mode caller's current token comes from, when it changes. */
      __publicField(this, "tokenSource");
      /** An app framed inside an AI tool, whose token comes from the Lemma view around it. */
      __publicField(this, "embedded");
      __publicField(this, "state", { status: "loading", user: null });
      __publicField(this, "listeners", /* @__PURE__ */ new Set());
      __publicField(this, "authCheckPromise", null);
      __publicField(this, "checkOver", new AbortController());
      __publicField(this, "authRevision", 0);
      /** When `state.user` was read from `/users/me`, for `recentUser`. */
      __publicField(this, "userReadAt", 0);
      /** Bumped by every write to the user: a read begun before it is stale. */
      __publicField(this, "userGeneration", 0);
      /** Stands for the person signed in: see `session`. */
      __publicField(this, "currentSession", {});
      /** Stands for whoever is signed in, and who that was last seen to be: see `person`. */
      __publicField(this, "currentPerson", {});
      __publicField(this, "personId", null);
      /** The `/users/me` read callers are sharing, across every client on this auth. */
      __publicField(this, "sharedUserRead", null);
      __publicField(this, "onUnauthorised", () => this.markUnauthenticated());
      this.apiUrl = apiUrl;
      this.authUrl = authUrl;
      this.injectedToken = (token == null ? void 0 : token.trim()) || detectInjectedToken();
      this.tokenSource = this.injectedToken ? tokenSource != null ? tokenSource : detectDevTokenSource(this.injectedToken) : null;
      this.embedded = !this.injectedToken && isEmbeddedInHost() ? new EmbeddedCredentials() : null;
      if (!this.injectedToken && !this.embedded) {
        ensureCookieSessionSupport(this.apiUrl, this.onUnauthorised);
      }
    }
    /** Whether requests carry a Bearer token rather than the session cookie. */
    get isTokenMode() {
      return this.injectedToken !== null || this.embedded !== null;
    }
    /** The Bearer token requests carry right now, if token-mode auth is active. */
    getBearerToken() {
      var _a2, _b, _c;
      return (_c = (_b = this.injectedToken) != null ? _b : (_a2 = this.embedded) == null ? void 0 : _a2.current()) != null ? _c : null;
    }
    /**
     * Resolves once requests can carry credentials: at once, except in an app
     * framed inside an AI tool, which waits for its first token from the view.
     */
    async ready() {
      if (this.embedded) await this.embedded.ready();
    }
    /**
     * A fresh token after a 401, where one can be had: from the view around a
     * framed app, or from a `tokenSource` (an app dev server renewing the CLI's
     * token, a phone app refreshing its session). The one held may have outlived
     * itself. False anywhere else, and when none came.
     */
    async renewEmbeddedToken() {
      if (this.tokenSource) {
        try {
          await this.refreshAccessToken();
          return true;
        } catch {
          return false;
        }
      }
      if (!this.embedded) return false;
      try {
        await this.embedded.renew();
        return true;
      } catch {
        return false;
      }
    }
    /** The current auth state. */
    getState() {
      return this.state;
    }
    /**
     * The signed-in user as the auth check read it from `/users/me`, if that was
     * within `maxAgeMs`; otherwise null.
     *
     * An app's first screen asked `/users/me` three times in a row -- the auth
     * check, then the pod-access check, then the page's own `useCurrentUser` --
     * each a round trip before its data requests could start. The hooks take
     * the check's answer instead while it is this fresh.
     */
    recentUser(maxAgeMs = 3e4) {
      if (this.state.status !== "authenticated" || !this.state.user) return null;
      return Date.now() - this.userReadAt <= maxAgeMs ? this.state.user : null;
    }
    /** The user changed since the check read them: `recentUser` answers null
     *  until the next read. */
    forgetRecentUser() {
      this.userReadAt = 0;
      this.userGeneration += 1;
    }
    /**
     * Run `read`, or join the one already running for the same signed-in
     * person with no user write since it began. Shared here, not per client,
     * because `withPod()` clients all sign in through this one manager.
     */
    shareUserRead(read) {
      var _a2, _b;
      const who = `${this.state.status}:${(_b = (_a2 = this.state.user) == null ? void 0 : _a2.id) != null ? _b : ""}`;
      const shared = this.sharedUserRead;
      if (shared && shared.generation === this.userGeneration && shared.who === who) return shared.promise;
      const promise = read().finally(() => {
        var _a3;
        if (((_a3 = this.sharedUserRead) == null ? void 0 : _a3.promise) === promise) this.sharedUserRead = null;
      });
      this.sharedUserRead = { generation: this.userGeneration, who, promise };
      return promise;
    }
    /**
     * An object that stands for the session as it is now, and gives way to
     * another whenever somebody signs in, out, or is found to be someone else.
     *
     * What is kept from an answer is kept against this, never against the
     * manager: one outlives a sign-out, and the next person to sign in would be
     * shown what the last one was allowed to see.
     */
    get session() {
      return this.currentSession;
    }
    /**
     * An object that stands for the person signed in, and gives way to another
     * once they sign out, or somebody else is found to be signed in.
     *
     * Unlike `session` it outlasts a refused request and a server that cannot
     * be asked: a request that waits to be sent again still may be, as long as
     * it would be sent in the same person's name.
     */
    get person() {
      return this.currentPerson;
    }
    /** True if currently authenticated (status === "authenticated"). */
    isAuthenticated() {
      return this.state.status === "authenticated";
    }
    /** Subscribe to auth state changes. Returns an unsubscribe function. */
    subscribe(listener) {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    }
    notify() {
      this.listeners.forEach((l) => l(this.state));
    }
    setState(state) {
      var _a2, _b, _c;
      if (state.status !== this.state.status || ((_a2 = state.user) == null ? void 0 : _a2.id) !== ((_b = this.state.user) == null ? void 0 : _b.id)) {
        this.sharedUserRead = null;
        this.currentSession = {};
      }
      const who = (_c = state.user) == null ? void 0 : _c.id;
      if (who && who !== this.personId) {
        if (this.personId !== null) this.currentPerson = {};
        this.personId = who;
      }
      this.state = state;
      this.notify();
    }
    assertBrowserContext() {
      if (typeof window === "undefined") {
        throw new Error("This auth method is only available in browser environments.");
      }
    }
    getCookie(name) {
      if (typeof document === "undefined") return void 0;
      const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
      return match ? decodeURIComponent(match[1]) : void 0;
    }
    getCookieDomainCandidates() {
      if (typeof window === "undefined") {
        return [void 0];
      }
      const host = window.location.hostname;
      const isIpv4 = /^\d{1,3}(?:\.\d{1,3}){3}$/.test(host);
      const isIpv6 = host.includes(":");
      if (!host || host === "localhost" || isIpv4 || isIpv6) {
        return [void 0];
      }
      const domains = /* @__PURE__ */ new Set();
      const parts = host.split(".").filter(Boolean);
      for (let i = 0; i < parts.length - 1; i += 1) {
        const candidate = parts.slice(i).join(".");
        if (!candidate) continue;
        domains.add(candidate);
        domains.add(`.${candidate}`);
      }
      return [void 0, ...domains];
    }
    expireCookie(name, domain) {
      if (typeof document === "undefined") return;
      const domainPart = domain ? `;domain=${domain}` : "";
      document.cookie = `${name}=;expires=Thu, 01 Jan 1970 00:00:00 GMT;max-age=0;path=/${domainPart};samesite=lax`;
      document.cookie = `${name}=;expires=Thu, 01 Jan 1970 00:00:00 GMT;max-age=0;path=/${domainPart}`;
    }
    /**
     * Defensive cleanup for stale SuperTokens frontend marker cookies/storage.
     * This helps recover when signout/session-expiry paths leave local markers behind.
     */
    clearFrontendSessionMarkers() {
      if (typeof window === "undefined") return;
      for (const key of SUPERTOKENS_FRONTEND_MARKER_KEYS) {
        try {
          window.localStorage.removeItem(key);
        } catch {
        }
        try {
          window.sessionStorage.removeItem(key);
        } catch {
        }
      }
      const domains = this.getCookieDomainCandidates();
      for (const key of SUPERTOKENS_FRONTEND_MARKER_KEYS) {
        for (const domain of domains) {
          this.expireCookie(key, domain);
        }
      }
    }
    applyUnauthenticatedState() {
      const next = { status: "unauthenticated", user: null };
      this.setState(next);
      return next;
    }
    clearInjectedToken() {
      this.injectedToken = null;
      clearTestingToken();
    }
    async rawSignOutViaBackend() {
      const antiCsrf = this.getCookie("sAntiCsrf");
      const headers = {
        Accept: "application/json",
        "Content-Type": "application/json",
        rid: "anti-csrf",
        "fdi-version": "4.2",
        "st-auth-mode": "cookie"
      };
      if (antiCsrf) {
        headers["anti-csrf"] = antiCsrf;
      }
      const separator = this.apiUrl.includes("?") ? "&" : "?";
      const signOutUrl = `${this.apiUrl.replace(/\/$/, "")}/st/auth/signout${separator}superTokensDoNotDoInterception=true`;
      await fetch(signOutUrl, {
        method: "POST",
        credentials: "include",
        headers
      });
    }
    /**
     * Check whether a cookie-backed session is active without mutating auth state.
     */
    async isAuthenticatedViaCookie() {
      if (this.isTokenMode) {
        return this.isAuthenticated();
      }
      try {
        const response = await fetch(`${this.apiUrl}/users/me`, {
          method: "GET",
          credentials: "include",
          headers: { Accept: "application/json" }
        });
        return response.status !== 401;
      } catch {
        return true;
      }
    }
    /**
     * Return a browser access token from the session layer.
     * Throws if no token is available.
     */
    async getAccessToken() {
      if (this.tokenSource) {
        return this.tokenSource.current();
      }
      if (this.injectedToken) {
        return this.injectedToken;
      }
      if (this.embedded) {
        return this.embedded.ready();
      }
      this.assertBrowserContext();
      ensureCookieSessionSupport(this.apiUrl, this.onUnauthorised);
      const token = await import_session2.default.getAccessToken();
      if (!token) {
        throw new Error("Token unavailable");
      }
      return token;
    }
    /**
     * Force a refresh-token flow and return the new access token.
     */
    async refreshAccessToken() {
      if (this.tokenSource) {
        const renewed = (await this.tokenSource.renew()).trim();
        if (!renewed) throw new Error("Token unavailable");
        this.injectedToken = renewed;
        return renewed;
      }
      if (this.injectedToken) {
        return this.injectedToken;
      }
      if (this.embedded) {
        return this.embedded.renew();
      }
      this.assertBrowserContext();
      ensureCookieSessionSupport(this.apiUrl, this.onUnauthorised);
      const refreshed = await import_session2.default.attemptRefreshingSession();
      if (!refreshed) {
        throw new Error("Session refresh failed");
      }
      const token = await import_session2.default.getAccessToken();
      if (!token) {
        throw new Error("Token unavailable");
      }
      return token;
    }
    /**
     * Build request headers for an API call.
     * Uses Bearer token if one was injected, otherwise omits Authorization
     * and lets cookies carry the session.
     */
    getRequestInit(init = {}) {
      const headers = toHeaderRecord(init.headers);
      if (!hasHeader(headers, "Accept")) {
        setHeader(headers, "Accept", "application/json");
      }
      const isFormData2 = typeof FormData !== "undefined" && init.body instanceof FormData;
      if (init.body !== void 0 && !isFormData2 && !hasHeader(headers, "Content-Type")) {
        setHeader(headers, "Content-Type", "application/json");
      }
      const bearer = this.getBearerToken();
      if (bearer) {
        setHeader(headers, "Authorization", `Bearer ${bearer}`);
      }
      return {
        ...init,
        credentials: this.isTokenMode ? "omit" : "include",
        headers
      };
    }
    /**
     * Call GET /users/me to determine auth state.
     * Sets internal state and notifies listeners.
     */
    checkAuth() {
      if (this.authCheckPromise) {
        return this.authCheckPromise;
      }
      const checking = this.performAuthCheck(this.authRevision).finally(() => {
        if (this.authCheckPromise === checking) this.authCheckPromise = null;
      });
      this.authCheckPromise = checking;
      return checking;
    }
    /**
     * One refresh for a pod app whose host remembers a session that ended.
     *
     * The session is shared between hosts by the HttpOnly cookies, but the
     * markers the browser SDK reads (`sFrontToken`, `st-last-access-token-update`)
     * are host-only on purpose, so a pod app keeps its own copy. If that copy is
     * half-cleared -- the update marker left behind with no front token, as a
     * failed refresh leaves it -- `doesSessionExist()` answers "no" without ever
     * asking. Signing in again renews the shared cookies but cannot reach this
     * host's marker, so the auth portal, which sees the session, sends the person
     * straight back to an app that does not: a redirect loop with no way out.
     * Drop the stale marker on this host and ask once: the refresh carries the
     * shared cookie and returns this host's own front token.
     *
     * Whether the API is on this origin or another one does not matter: the
     * marker is always this host's, and the refresh cookie travels to the API
     * either way. Once per page, so a genuinely signed-out app costs one refused
     * refresh per load rather than a storm.
     *
     * The refresh is asked for directly, not through `doesSessionExist()`, which
     * folds a network error or a 5xx into "no": an API mid-deploy would sign the
     * person out instead of being waited out. A refresh that fails that way
     * throws, and the caller reads it as unreachable.
     */
    async recoverHalfClearedSession() {
      if (markerRecoveryTried || typeof document === "undefined") return false;
      markerRecoveryTried = true;
      dropUpdateMarker();
      return import_session2.default.attemptRefreshingSession();
    }
    /**
     * Whether the API answers at all -- its liveness probe, not a session check.
     * What a retry after `unreachable` should wait on, so that an outage does
     * not spend the refresh breaker's budget and trip it into a sign-out.
     */
    isReachable() {
      return probeReachable(this.apiUrl);
    }
    /**
     * The local session, with the reason when there is none.
     *
     * `doesSessionExist()` folds every failed refresh into "no": a 401, a server
     * that did not answer, and SuperTokens' duplicate-cookie answer -- a 200
     * with no `front-token`, which the SDK throws on without saving anything.
     * One direct refresh tells them apart. It also is the retry the duplicate
     * answer needs: the server cleared the stray copy on that response, so this
     * refresh carries one cookie and succeeds.
     *
     * A half-cleared host takes the recovery instead of that refresh. There,
     * `attemptRefreshingSession()` never reaches the network: it answers from
     * the marker and fires `UNAUTHORISED` on the way out, which marks this
     * manager signed out and so discards the result of the very check that is
     * about to repair the session.
     */
    async localSession() {
      const halfCleared = isHalfCleared();
      try {
        if (await import_session2.default.doesSessionExist()) return "exists";
      } catch (error) {
        return refreshFailureKind(error);
      }
      if (halfCleared) {
        if (!cameFromThisSite(this.authUrl)) return "absent";
        try {
          return await this.recoverHalfClearedSession() ? "exists" : "absent";
        } catch (error) {
          return refreshFailureKind(error);
        }
      }
      try {
        if (await import_session2.default.attemptRefreshingSession()) return "exists";
      } catch (error) {
        if (refreshFailureKind(error) === "unreachable") return "unreachable";
      }
      return "absent";
    }
    /**
     * The answer to `ask`, or the failure of a server that did not answer: none
     * came in time, or the session changed under the check and nobody waits for
     * it any more. A check left out on a dead connection would otherwise hold up
     * every one after it, since only one goes at a time.
     */
    async answered(ask) {
      const over = this.checkOver.signal;
      const asking = new AbortController();
      const unanswered = new Promise((_, reject) => {
        asking.signal.addEventListener("abort", () => reject(new TypeError("The session check was not answered")));
      });
      const giveUp = () => asking.abort();
      const timer = setTimeout(giveUp, CHECK_TIMEOUT_MS);
      over.addEventListener("abort", giveUp);
      try {
        return await Promise.race([ask(asking.signal), unanswered]);
      } finally {
        clearTimeout(timer);
        over.removeEventListener("abort", giveUp);
      }
    }
    /** Whoever was signed in is leaving, whatever the state said of them. */
    endSession() {
      this.sharedUserRead = null;
      this.currentSession = {};
      this.currentPerson = {};
      this.personId = null;
    }
    /** What the check under way finds out is no longer wanted. */
    endCheck() {
      this.authRevision += 1;
      this.authCheckPromise = null;
      this.checkOver.abort();
      this.checkOver = new AbortController();
    }
    async performAuthCheck(revision) {
      const generation = this.userGeneration;
      const unauthenticated = () => revision === this.authRevision ? this.applyUnauthenticatedState() : this.state;
      const unreachable = () => {
        if (revision !== this.authRevision) return this.state;
        const next = { status: "unreachable", user: null };
        this.setState(next);
        return next;
      };
      this.setState({ status: "loading", user: null });
      if (!this.isTokenMode && typeof window !== "undefined") {
        ensureCookieSessionSupport(this.apiUrl, this.onUnauthorised);
        const local = await this.answered(() => this.localSession()).catch((error) => refreshFailureKind(error));
        if (local === "unreachable") return unreachable();
        if (local === "absent") return unauthenticated();
      }
      if (this.embedded) {
        try {
          await this.embedded.ready();
        } catch {
          return unauthenticated();
        }
      }
      if (revision !== this.authRevision) return this.state;
      try {
        const { response, user } = await this.answered(async (signal) => {
          const given = await fetch(
            `${this.apiUrl}/users/me`,
            this.getRequestInit({ method: "GET", signal })
          );
          return { response: given, user: given.ok ? await given.json() : null };
        });
        if (response.status === 401) {
          return unauthenticated();
        }
        if (isUnreachableStatus(response.status)) {
          return unreachable();
        }
        if (!user) {
          return unauthenticated();
        }
        if (revision !== this.authRevision) return this.state;
        if (generation === this.userGeneration) this.userReadAt = Date.now();
        const next = { status: "authenticated", user };
        this.setState(next);
        return next;
      } catch (error) {
        return refreshFailureKind(error) === "unreachable" ? unreachable() : unauthenticated();
      }
    }
    /**
     * Mark the session as unauthenticated (e.g. after a 401 response).
     * Does NOT redirect — call redirectToAuth() explicitly if desired.
     */
    markUnauthenticated() {
      this.endCheck();
      this.applyUnauthenticatedState();
    }
    /**
     * Sign out the current user session.
     * Returns true when the session is no longer active.
     */
    async signOut() {
      this.endCheck();
      this.endSession();
      this.userGeneration += 1;
      if (this.injectedToken) {
        this.clearInjectedToken();
        this.markUnauthenticated();
        return true;
      }
      if (this.embedded) {
        this.markUnauthenticated();
        return true;
      }
      this.assertBrowserContext();
      ensureCookieSessionSupport(this.apiUrl, this.onUnauthorised);
      try {
        await import_session2.default.signOut();
      } catch {
      }
      if (await this.isAuthenticatedViaCookie()) {
        try {
          await this.rawSignOutViaBackend();
        } catch {
        }
      }
      this.clearFrontendSessionMarkers();
      const isAuthenticated = await this.isAuthenticatedViaCookie();
      if (!isAuthenticated) {
        this.endSession();
        this.markUnauthenticated();
      }
      return !isAuthenticated;
    }
    /**
     * Build auth URL for login/signup/custom auth sub-path.
     */
    getAuthUrl(options = {}) {
      return buildAuthUrl(this.authUrl, options);
    }
    /**
     * Build upstream/federated logout URL.
     */
    getFederatedLogoutUrl(options = {}) {
      return buildFederatedLogoutUrl(this.authUrl, options);
    }
    /**
     * Redirect to the auth service, passing the current URL as redirect_uri.
     * After the user authenticates, the auth service should redirect back to
     * the original URL and set the session cookie.
     */
    redirectToAuth(options = {}) {
      var _a2;
      if (typeof window === "undefined") {
        return;
      }
      const redirectUri = (_a2 = options.redirectUri) != null ? _a2 : window.location.href;
      const url = this.getAuthUrl({ ...options, redirectUri });
      if (window.top && window.top !== window.self) {
        try {
          window.top.location.href = url;
          return;
        } catch {
        }
      }
      window.location.href = url;
    }
    /**
     * Optional full logout flow:
     * 1. clear local SDK/session cookies
     * 2. redirect to auth service logout endpoint to terminate upstream SSO
     */
    async redirectToFederatedLogout(options = {}) {
      var _a2, _b;
      this.assertBrowserContext();
      const redirectUri = (_a2 = options.redirectUri) != null ? _a2 : window.location.href;
      const localSignOut = (_b = options.localSignOut) != null ? _b : true;
      if (localSignOut) {
        await this.signOut();
      }
      window.location.href = this.getFederatedLogoutUrl({
        ...options,
        redirectUri
      });
    }
  };

  // src/run-utils.ts
  var FUNCTION_TERMINAL = /* @__PURE__ */ new Set(["COMPLETED", "FAILED", "CANCELLED"]);
  function normalizeRunStatus(status) {
    if (typeof status !== "string") {
      return void 0;
    }
    const normalized = status.trim().toUpperCase();
    return normalized.length > 0 ? normalized : void 0;
  }
  function isTerminalFunctionStatus(status) {
    const normalized = normalizeRunStatus(status);
    return !!normalized && FUNCTION_TERMINAL.has(normalized);
  }
  async function sleep(ms, signal) {
    if (!Number.isFinite(ms) || ms <= 0) {
      return;
    }
    await new Promise((resolve2, reject) => {
      const timer = setTimeout(() => {
        signal == null ? void 0 : signal.removeEventListener("abort", onAbort);
        resolve2();
      }, ms);
      const onAbort = () => {
        clearTimeout(timer);
        signal == null ? void 0 : signal.removeEventListener("abort", onAbort);
        reject(new DOMException("Operation aborted", "AbortError"));
      };
      if (signal == null ? void 0 : signal.aborted) {
        clearTimeout(timer);
        reject(new DOMException("Operation aborted", "AbortError"));
        return;
      }
      signal == null ? void 0 : signal.addEventListener("abort", onAbort, { once: true });
    });
  }
  function nextBackoffDelay(attempt, options = {}) {
    var _a2, _b, _c;
    const baseMs = (_a2 = options.baseMs) != null ? _a2 : 500;
    const maxMs = (_b = options.maxMs) != null ? _b : 6e3;
    const factor = (_c = options.factor) != null ? _c : 2;
    const safeAttempt = Math.max(0, Math.floor(attempt));
    const delay = Math.round(baseMs * Math.pow(factor, safeAttempt));
    return Math.min(Math.max(baseMs, delay), maxMs);
  }
  var FUNCTION_RUN_FIRST_POLL_MS = 250;
  function functionRunPollDelay(attempt, maxMs) {
    const cap = Number.isFinite(maxMs) && maxMs > 0 ? maxMs : FUNCTION_RUN_FIRST_POLL_MS;
    return nextBackoffDelay(attempt, {
      baseMs: Math.min(FUNCTION_RUN_FIRST_POLL_MS, cap),
      maxMs: cap
    });
  }
  var RETRYABLE_STATUS = /* @__PURE__ */ new Set([429, 502, 503, 504]);
  var ALWAYS_RETRYABLE_STATUS = /* @__PURE__ */ new Set([429]);
  var REPLAYABLE_METHODS = /* @__PURE__ */ new Set([
    "GET",
    "HEAD",
    "OPTIONS"
  ]);
  function isRetryableRequest(status, method) {
    if (!RETRYABLE_STATUS.has(status)) {
      return false;
    }
    if (ALWAYS_RETRYABLE_STATUS.has(status)) {
      return true;
    }
    return method !== void 0 && REPLAYABLE_METHODS.has(method.toUpperCase());
  }
  function serverRetryAfterMs(retryAfter) {
    if (!retryAfter) {
      return null;
    }
    const seconds = Number(retryAfter);
    if (Number.isFinite(seconds) && seconds >= 0) {
      return Math.min(seconds * 1e3, 3e4);
    }
    const dateMs = Date.parse(retryAfter);
    if (!Number.isNaN(dateMs)) {
      return Math.max(0, Math.min(dateMs - Date.now(), 3e4));
    }
    return null;
  }
  function applyJitter(delayMs, random = Math.random) {
    if (!Number.isFinite(delayMs) || delayMs <= 0) {
      return 0;
    }
    const half = delayMs / 2;
    return Math.round(half + random() * half);
  }
  function retryDelayForStatus(status, method, attempt, maxRetries, retryAfterHeader, random = Math.random) {
    if (!isRetryableRequest(status, method) || attempt >= maxRetries) {
      return null;
    }
    const serverMs = serverRetryAfterMs(retryAfterHeader);
    if (serverMs !== null) {
      return serverMs;
    }
    return applyJitter(nextBackoffDelay(attempt), random);
  }

  // src/retry-budget.ts
  var FULL = 40;
  var REFILL = 0.5;
  var RetryBudget = class {
    constructor() {
      __publicField(this, "left", FULL);
    }
    forRequest() {
      let paid = 0;
      return {
        saw: (status) => {
          if (RETRYABLE_STATUS.has(status)) return;
          this.left = Math.min(FULL, this.left + Math.max(paid, REFILL));
          paid = 0;
        },
        take: (status, retryAfter) => {
          const asked2 = status === 429 && serverRetryAfterMs(retryAfter) !== null;
          if (!asked2 && this.left <= FULL / 2) return false;
          const price = Math.min(1, this.left);
          this.left -= price;
          paid += price;
          return true;
        }
      };
    }
  };
  var budgets = /* @__PURE__ */ new WeakMap();
  function retryBudgetFor(auth) {
    let budget = budgets.get(auth);
    if (!budget) {
      budget = new RetryBudget();
      budgets.set(auth, budget);
    }
    return budget;
  }

  // src/version.ts
  var SDK_VERSION = "0.11.0";
  var CLIENT_HEADER_NAME = "X-Lemma-Client";
  var APP_HEADER_NAME = "X-Lemma-App";
  var KNOWN_CLIENTS = [
    "lemma-sdk-ts",
    "lemma-web",
    "lemma-desktop",
    "lemma-app",
    "lemma-cli"
  ];
  var DEFAULT_CLIENT = "lemma-sdk-ts";
  function clientHeaderValue(client = DEFAULT_CLIENT) {
    const named = KNOWN_CLIENTS.includes(client) ? client : DEFAULT_CLIENT;
    return `${named}/${SDK_VERSION}`;
  }
  function shouldSendClientHeader(apiUrl, method) {
    const normalizedMethod = method.toUpperCase();
    if (normalizedMethod !== "GET" && normalizedMethod !== "HEAD") {
      return true;
    }
    if (typeof window === "undefined") {
      return true;
    }
    try {
      return new URL(apiUrl, window.location.origin).origin === window.location.origin;
    } catch {
      return true;
    }
  }

  // src/http.ts
  var DEPRECATION_HEADER = "x-lemma-deprecation";
  var warnedDeprecations = /* @__PURE__ */ new Set();
  function noteDeprecation(headers) {
    const message = headers.get(DEPRECATION_HEADER);
    if (!message || warnedDeprecations.has(message)) return;
    warnedDeprecations.add(message);
    console.warn(`[lemma] ${message}`);
  }
  var DEFAULT_TIMEOUT_MS = 3e4;
  var DEFAULT_MAX_RETRIES = 2;
  var ApiError = class extends Error {
    constructor(statusCode, message, code, details, rawResponse) {
      super(message);
      __publicField(this, "statusCode", statusCode);
      __publicField(this, "code", code);
      __publicField(this, "details", details);
      __publicField(this, "rawResponse", rawResponse);
      /** Server correlation id (X-Request-Id) when present — quote it in bug reports. */
      __publicField(this, "requestId");
      this.name = "ApiError";
    }
  };
  var UnauthorizedError = class extends ApiError {
    constructor() {
      super(...arguments);
      __publicField(this, "name", "UnauthorizedError");
    }
  };
  var ForbiddenError = class extends ApiError {
    constructor() {
      super(...arguments);
      __publicField(this, "name", "ForbiddenError");
    }
  };
  var NotFoundError = class extends ApiError {
    constructor() {
      super(...arguments);
      __publicField(this, "name", "NotFoundError");
    }
  };
  var ConflictError = class extends ApiError {
    constructor() {
      super(...arguments);
      __publicField(this, "name", "ConflictError");
    }
  };
  var RateLimitError = class extends ApiError {
    constructor(message, code, details, rawResponse, retryAfterMs) {
      super(429, message, code, details, rawResponse);
      __publicField(this, "retryAfterMs", retryAfterMs);
      __publicField(this, "name", "RateLimitError");
    }
  };
  var ServerError = class extends ApiError {
    constructor(statusCode, message, code, details, rawResponse, retryAfterMs) {
      super(statusCode, message, code, details, rawResponse);
      __publicField(this, "retryAfterMs", retryAfterMs);
      __publicField(this, "name", "ServerError");
    }
  };
  var FunctionRunFailedError = class extends Error {
    constructor(run) {
      var _a2, _b, _c, _d;
      super(`Function run ${run.id} ${String((_a2 = run.status) != null ? _a2 : "FAILED")}: ${(_b = run.error) != null ? _b : "no error was recorded"}`);
      __publicField(this, "run", run);
      __publicField(this, "name", "FunctionRunFailedError");
      __publicField(this, "runId");
      __publicField(this, "error");
      __publicField(this, "logs");
      this.runId = run.id;
      this.error = (_c = run.error) != null ? _c : null;
      this.logs = (_d = run.logs) != null ? _d : null;
    }
  };
  var NetworkError = class extends Error {
    constructor(message, cause) {
      super(message);
      __publicField(this, "cause", cause);
      __publicField(this, "name", "NetworkError");
    }
  };
  var CONNECTION_ERROR_CODES = [
    "CONNECTION_REQUIRED",
    "REAUTH_REQUIRED",
    "CONNECTOR_NEEDS_ACCOUNT",
    "CONNECTOR_UNAVAILABLE",
    "CONNECTION_REQUIRES_PERSON"
  ];
  function detailString(details, key) {
    if (!details || typeof details !== "object") return null;
    const value = details[key];
    return typeof value === "string" && value ? value : null;
  }
  var ConnectionRequiredError = class extends ApiError {
    constructor(status, message, code, details, rawResponse) {
      super(status, message, code, details, rawResponse);
      __publicField(this, "name", "ConnectionRequiredError");
      /** Where to connect or reconnect: the pod's Connections page, on this connector. */
      __publicField(this, "connectUrl");
      /** The pod connector's slug. */
      __publicField(this, "podConnector");
      /** The catalog connector behind it, e.g. `gmail`, when the server named it. */
      __publicField(this, "connectorId");
      this.connectUrl = detailString(details, "connect_url");
      this.podConnector = detailString(details, "pod_connector");
      this.connectorId = detailString(details, "connector_id");
    }
    /** Reconnecting an expired sign-in, as against connecting for the first time. */
    get isReauth() {
      return this.code === "REAUTH_REQUIRED";
    }
    /**
     * Go and fix it: open `connectUrl`. Inside an embedded app the page leaves
     * the frame for a new tab, since a pod app's frame may not navigate the
     * window above it; elsewhere the current page goes there, and the
     * Connections page returns the person once connected. Returns false when
     * there is nowhere to go (no `connectUrl`, or no browser).
     */
    connect(options = {}) {
      if (!this.connectUrl) return false;
      const view = globalThis.window;
      if (!view) return false;
      let framed = false;
      try {
        framed = view.top !== view;
      } catch {
        framed = true;
      }
      if (options.newTab || framed) {
        view.open(this.connectUrl, "_blank", "noopener");
        return true;
      }
      view.location.assign(this.connectUrl);
      return true;
    }
  };
  function isConnectionRequiredError(error) {
    return error instanceof ConnectionRequiredError;
  }
  function apiErrorFromStatus(status, message, code, details, rawResponse, retryAfterMsValue) {
    if (code && CONNECTION_ERROR_CODES.includes(code)) {
      return new ConnectionRequiredError(status, message, code, details, rawResponse);
    }
    switch (status) {
      case 401:
        return new UnauthorizedError(status, message, code, details, rawResponse);
      case 403:
        return new ForbiddenError(status, message, code, details, rawResponse);
      case 404:
        return new NotFoundError(status, message, code, details, rawResponse);
      case 409:
        return new ConflictError(status, message, code, details, rawResponse);
      case 429:
        return new RateLimitError(message, code, details, rawResponse, retryAfterMsValue);
      default:
        return status >= 500 ? new ServerError(status, message, code, details, rawResponse, retryAfterMsValue) : new ApiError(status, message, code, details, rawResponse);
    }
  }
  var CONNECTOR_PROVIDER_CODE_PREFIX = "OPERATION_EXECUTION_";
  function isSessionRejection(status, code) {
    return status === 401 && !(code == null ? void 0 : code.startsWith(CONNECTOR_PROVIDER_CODE_PREFIX));
  }
  var HttpClient = class {
    constructor(apiUrl, auth, options = {}) {
      __publicField(this, "apiUrl", apiUrl);
      __publicField(this, "auth", auth);
      __publicField(this, "timeoutMs");
      __publicField(this, "maxRetries");
      __publicField(this, "clientHeader");
      __publicField(this, "appId");
      __publicField(this, "budget");
      var _a2, _b;
      this.timeoutMs = (_a2 = options.timeoutMs) != null ? _a2 : DEFAULT_TIMEOUT_MS;
      this.maxRetries = (_b = options.maxRetries) != null ? _b : DEFAULT_MAX_RETRIES;
      this.clientHeader = clientHeaderValue(options.client);
      this.appId = options.appId;
      this.budget = retryBudgetFor(auth);
    }
    getBaseUrl() {
      return this.apiUrl;
    }
    /** fetch with a default timeout, normalizing transport failures into NetworkError. */
    async fetchWithTimeout(url, init, userSignal) {
      var _a2;
      const controller = new AbortController();
      let timedOut = false;
      const timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, this.timeoutMs);
      const onAbort = () => controller.abort();
      if (userSignal) {
        if (userSignal.aborted) controller.abort();
        else userSignal.addEventListener("abort", onAbort, { once: true });
      }
      try {
        return await fetch(url, { ...init, signal: controller.signal });
      } catch (error) {
        if (timedOut) {
          throw new NetworkError(`Request timed out after ${this.timeoutMs}ms`, error);
        }
        if (userSignal == null ? void 0 : userSignal.aborted) {
          throw error;
        }
        throw new NetworkError(
          `Network request failed: ${String((_a2 = error == null ? void 0 : error.message) != null ? _a2 : error)}`,
          error
        );
      } finally {
        clearTimeout(timer);
        userSignal == null ? void 0 : userSignal.removeEventListener("abort", onAbort);
      }
    }
    buildUrl(path, params) {
      let url = `${this.apiUrl}${path}`;
      if (!params) {
        return url;
      }
      const qs = Object.entries(params).filter(([, value]) => value !== void 0 && value !== null).map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`).join("&");
      if (qs) {
        url += `?${qs}`;
      }
      return url;
    }
    mergeHeaders(base, extra) {
      var _a2;
      if (!extra) {
        return base;
      }
      const merged = new Headers((_a2 = base.headers) != null ? _a2 : {});
      const extraHeaders = new Headers(extra);
      extraHeaders.forEach((value, key) => merged.set(key, value));
      return {
        ...base,
        headers: merged
      };
    }
    async parseError(response) {
      var _a2, _b;
      let message = response.statusText || "Request failed";
      let code;
      let details;
      let raw = null;
      try {
        const body = await response.json();
        raw = body;
        if (body && typeof body === "object") {
          const record = body;
          if (typeof record.message === "string") {
            message = record.message;
          }
          if (typeof record.code === "string") {
            code = record.code;
          }
          details = record.details;
        }
      } catch {
      }
      const retryMs = (_a2 = serverRetryAfterMs(response.headers.get("retry-after"))) != null ? _a2 : void 0;
      const error = apiErrorFromStatus(response.status, message, code, details, raw, retryMs);
      error.requestId = (_b = response.headers.get("x-request-id")) != null ? _b : void 0;
      return error;
    }
    /** The error a refused response becomes, once the session has been told
     *  whether it was the one refused. The body has to be read first: the code
     *  in it is what tells a dead session from a connector's rejected key. */
    async failure(response) {
      const error = await this.parseError(response);
      if (isSessionRejection(error.statusCode, error.code)) {
        this.auth.markUnauthenticated();
      }
      return error;
    }
    getRequestBody(options) {
      if (options.rawBody !== void 0) {
        return options.rawBody;
      }
      if (options.body === void 0) {
        return void 0;
      }
      if (options.isFormData && options.body instanceof FormData) {
        return options.body;
      }
      return JSON.stringify(options.body);
    }
    buildRequestInit(method, options) {
      const initBase = {
        method,
        body: this.getRequestBody(options),
        signal: options.signal
      };
      const withAuth = this.auth.getRequestInit(initBase);
      const withClient = shouldSendClientHeader(this.apiUrl, method) ? this.mergeHeaders(withAuth, {
        [CLIENT_HEADER_NAME]: this.clientHeader,
        ...this.appId ? { [APP_HEADER_NAME]: this.appId } : {}
      }) : withAuth;
      return this.mergeHeaders(withClient, options.headers);
    }
    async request(method, path, options = {}) {
      var _a2;
      const url = this.buildUrl(path, options.params);
      await this.auth.ready();
      const { person } = this.auth;
      let init = this.buildRequestInit(method, options);
      let renewed = false;
      const repeats = this.budget.forRequest();
      for (let attempt = 0; ; attempt++) {
        const response = await this.fetchWithTimeout(url, init, options.signal);
        repeats.saw(response.status);
        if (response.status === 401) {
          const error = await this.parseError(response);
          const sessionGone = isSessionRejection(error.statusCode, error.code);
          if (sessionGone && !renewed && await this.auth.renewEmbeddedToken()) {
            renewed = true;
            init = this.buildRequestInit(method, options);
            continue;
          }
          if (sessionGone) {
            this.auth.markUnauthenticated();
          }
          throw error;
        }
        const retryAfter = response.headers.get("retry-after");
        const retryDelay = retryDelayForStatus(response.status, method, attempt, this.maxRetries, retryAfter);
        if (retryDelay !== null && repeats.take(response.status, retryAfter)) {
          await sleep(retryDelay, options.signal);
          if (this.auth.person === person) continue;
        }
        if (!response.ok) {
          throw await this.failure(response);
        }
        noteDeprecation(response.headers);
        if (response.status === 204) {
          return void 0;
        }
        const contentType = (_a2 = response.headers.get("content-type")) != null ? _a2 : "";
        if (contentType.includes("application/json")) {
          return response.json();
        }
        return response.text();
      }
    }
    async stream(path, options = {}) {
      const response = await this.streamResponse(path, options);
      if (!response.body) {
        throw new ApiError(response.status, "Stream response had no body.");
      }
      return response.body;
    }
    /**
     * `stream`, but the whole successful `Response` rather than only its body.
     *
     * For a caller that has to read the status as well as the bytes: a ranged
     * read is only a slice if it came back 206, and a server that ignored the
     * `Range` answers 200 with the file from byte 0.
     */
    async streamResponse(path, options = {}) {
      var _a2, _b, _c;
      await this.auth.ready();
      let response;
      try {
        response = await fetch(
          this.buildUrl(path, options.params),
          this.buildRequestInit((_a2 = options.method) != null ? _a2 : "GET", {
            ...options,
            headers: {
              Accept: "text/event-stream",
              ...options.headers
            }
          })
        );
      } catch (error) {
        if ((_b = options.signal) == null ? void 0 : _b.aborted) {
          throw error;
        }
        throw new NetworkError(
          `Network request failed: ${String((_c = error == null ? void 0 : error.message) != null ? _c : error)}`,
          error
        );
      }
      if (!response.ok) {
        throw await this.failure(response);
      }
      return response;
    }
    /**
     * A binary response, optionally only part of one.
     *
     * `headers` exists for `Range`. Without it a file past the server's
     * single-read ceiling was simply unreachable through this client: the read
     * was capped and there was no way to ask for the rest.
     */
    async requestBytes(method, path, options = {}) {
      return (await this.requestBytesResponse(method, path, options)).blob;
    }
    /**
     * `requestBytes`, with the status and `Content-Range` it came back with.
     *
     * A ranged read needs them: 206 (or a `Content-Range` starting where it
     * asked) is the only evidence the server honoured the `Range` rather than
     * answering with the whole file again.
     */
    async requestBytesResponse(method, path, options = {}) {
      const url = `${this.apiUrl}${path}`;
      await this.auth.ready();
      const init = this.auth.getRequestInit({ method });
      if (options.headers) {
        init.headers = { ...init.headers, ...options.headers };
      }
      const response = await this.fetchWithTimeout(url, init);
      if (!response.ok) {
        throw await this.failure(response);
      }
      return {
        blob: await response.blob(),
        status: response.status,
        contentRange: response.headers.get("Content-Range")
      };
    }
  };

  // src/openapi_client/core/ApiError.ts
  var ApiError2 = class extends Error {
    constructor(request2, response, message) {
      super(message);
      __publicField(this, "url");
      __publicField(this, "status");
      __publicField(this, "statusText");
      __publicField(this, "body");
      __publicField(this, "request");
      __publicField(this, "headers");
      this.name = "ApiError";
      this.url = response.url;
      this.status = response.status;
      this.statusText = response.statusText;
      this.body = response.body;
      this.request = request2;
      this.headers = response.headers;
    }
  };

  // src/openapi_client/core/CancelablePromise.ts
  var CancelError = class extends Error {
    constructor(message) {
      super(message);
      this.name = "CancelError";
    }
    get isCancelled() {
      return true;
    }
  };
  var _isResolved, _isRejected, _isCancelled, _cancelHandlers, _promise, _resolve, _reject;
  var CancelablePromise = class {
    constructor(executor) {
      __privateAdd(this, _isResolved);
      __privateAdd(this, _isRejected);
      __privateAdd(this, _isCancelled);
      __privateAdd(this, _cancelHandlers);
      __privateAdd(this, _promise);
      __privateAdd(this, _resolve);
      __privateAdd(this, _reject);
      __privateSet(this, _isResolved, false);
      __privateSet(this, _isRejected, false);
      __privateSet(this, _isCancelled, false);
      __privateSet(this, _cancelHandlers, []);
      __privateSet(this, _promise, new Promise((resolve2, reject) => {
        __privateSet(this, _resolve, resolve2);
        __privateSet(this, _reject, reject);
        const onResolve = (value) => {
          if (__privateGet(this, _isResolved) || __privateGet(this, _isRejected) || __privateGet(this, _isCancelled)) {
            return;
          }
          __privateSet(this, _isResolved, true);
          if (__privateGet(this, _resolve)) __privateGet(this, _resolve).call(this, value);
        };
        const onReject = (reason) => {
          if (__privateGet(this, _isResolved) || __privateGet(this, _isRejected) || __privateGet(this, _isCancelled)) {
            return;
          }
          __privateSet(this, _isRejected, true);
          if (__privateGet(this, _reject)) __privateGet(this, _reject).call(this, reason);
        };
        const onCancel = (cancelHandler) => {
          if (__privateGet(this, _isResolved) || __privateGet(this, _isRejected) || __privateGet(this, _isCancelled)) {
            return;
          }
          __privateGet(this, _cancelHandlers).push(cancelHandler);
        };
        Object.defineProperty(onCancel, "isResolved", {
          get: () => __privateGet(this, _isResolved)
        });
        Object.defineProperty(onCancel, "isRejected", {
          get: () => __privateGet(this, _isRejected)
        });
        Object.defineProperty(onCancel, "isCancelled", {
          get: () => __privateGet(this, _isCancelled)
        });
        return executor(onResolve, onReject, onCancel);
      }));
    }
    get [Symbol.toStringTag]() {
      return "Cancellable Promise";
    }
    then(onFulfilled, onRejected) {
      return __privateGet(this, _promise).then(onFulfilled, onRejected);
    }
    catch(onRejected) {
      return __privateGet(this, _promise).catch(onRejected);
    }
    finally(onFinally) {
      return __privateGet(this, _promise).finally(onFinally);
    }
    cancel() {
      if (__privateGet(this, _isResolved) || __privateGet(this, _isRejected) || __privateGet(this, _isCancelled)) {
        return;
      }
      __privateSet(this, _isCancelled, true);
      if (__privateGet(this, _cancelHandlers).length) {
        try {
          for (const cancelHandler of __privateGet(this, _cancelHandlers)) {
            cancelHandler();
          }
        } catch (error) {
          console.warn("Cancellation threw an error", error);
          return;
        }
      }
      __privateGet(this, _cancelHandlers).length = 0;
      if (__privateGet(this, _reject)) __privateGet(this, _reject).call(this, new CancelError("Request aborted"));
    }
    get isCancelled() {
      return __privateGet(this, _isCancelled);
    }
  };
  _isResolved = new WeakMap();
  _isRejected = new WeakMap();
  _isCancelled = new WeakMap();
  _cancelHandlers = new WeakMap();
  _promise = new WeakMap();
  _resolve = new WeakMap();
  _reject = new WeakMap();

  // src/openapi_client/core/OpenAPI.ts
  var OpenAPI = {
    BASE: "",
    VERSION: "0.11.0",
    WITH_CREDENTIALS: false,
    CREDENTIALS: "include",
    TOKEN: void 0,
    USERNAME: void 0,
    PASSWORD: void 0,
    HEADERS: void 0,
    ENCODE_PATH: void 0
  };

  // src/openapi_client/core/request.ts
  var isDefined = (value) => {
    return value !== void 0 && value !== null;
  };
  var isString = (value) => {
    return typeof value === "string";
  };
  var isStringWithValue = (value) => {
    return isString(value) && value !== "";
  };
  var isBlob = (value) => {
    return typeof value === "object" && typeof value.type === "string" && typeof value.stream === "function" && typeof value.arrayBuffer === "function" && typeof value.constructor === "function" && typeof value.constructor.name === "string" && /^(Blob|File)$/.test(value.constructor.name) && /^(Blob|File)$/.test(value[Symbol.toStringTag]);
  };
  var isFormData = (value) => {
    return value instanceof FormData;
  };
  var base64 = (str) => {
    try {
      return btoa(str);
    } catch (err) {
      return Buffer.from(str).toString("base64");
    }
  };
  var getQueryString = (params) => {
    const qs = [];
    const append = (key, value) => {
      qs.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
    };
    const process2 = (key, value) => {
      if (isDefined(value)) {
        if (Array.isArray(value)) {
          value.forEach((v) => {
            process2(key, v);
          });
        } else if (typeof value === "object") {
          Object.entries(value).forEach(([k, v]) => {
            process2(`${key}[${k}]`, v);
          });
        } else {
          append(key, value);
        }
      }
    };
    Object.entries(params).forEach(([key, value]) => {
      process2(key, value);
    });
    if (qs.length > 0) {
      return `?${qs.join("&")}`;
    }
    return "";
  };
  var getUrl = (config, options) => {
    const encoder = config.ENCODE_PATH || encodeURI;
    const path = options.url.replace("{api-version}", config.VERSION).replace(/{(.*?)}/g, (substring, group) => {
      var _a2;
      if ((_a2 = options.path) == null ? void 0 : _a2.hasOwnProperty(group)) {
        return encoder(String(options.path[group]));
      }
      return substring;
    });
    const url = `${config.BASE}${path}`;
    if (options.query) {
      return `${url}${getQueryString(options.query)}`;
    }
    return url;
  };
  var getFormData = (options) => {
    if (options.formData) {
      const formData = new FormData();
      const process2 = (key, value) => {
        if (isString(value) || isBlob(value)) {
          formData.append(key, value);
        } else {
          formData.append(key, JSON.stringify(value));
        }
      };
      Object.entries(options.formData).filter(([_, value]) => isDefined(value)).forEach(([key, value]) => {
        if (Array.isArray(value)) {
          value.forEach((v) => process2(key, v));
        } else {
          process2(key, value);
        }
      });
      return formData;
    }
    return void 0;
  };
  var resolve = async (options, resolver) => {
    if (typeof resolver === "function") {
      return resolver(options);
    }
    return resolver;
  };
  var getHeaders = async (config, options) => {
    const [token, username, password, additionalHeaders] = await Promise.all([
      resolve(options, config.TOKEN),
      resolve(options, config.USERNAME),
      resolve(options, config.PASSWORD),
      resolve(options, config.HEADERS)
    ]);
    const headers = Object.entries({
      Accept: "application/json",
      ...additionalHeaders,
      ...options.headers
    }).filter(([_, value]) => isDefined(value)).reduce((headers2, [key, value]) => ({
      ...headers2,
      [key]: String(value)
    }), {});
    if (isStringWithValue(token)) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    if (isStringWithValue(username) && isStringWithValue(password)) {
      const credentials = base64(`${username}:${password}`);
      headers["Authorization"] = `Basic ${credentials}`;
    }
    if (options.body !== void 0) {
      if (options.mediaType) {
        headers["Content-Type"] = options.mediaType;
      } else if (isBlob(options.body)) {
        headers["Content-Type"] = options.body.type || "application/octet-stream";
      } else if (isString(options.body)) {
        headers["Content-Type"] = "text/plain";
      } else if (!isFormData(options.body)) {
        headers["Content-Type"] = "application/json";
      }
    }
    return new Headers(headers);
  };
  var getRequestBody = (options) => {
    var _a2;
    if (options.body !== void 0) {
      if ((_a2 = options.mediaType) == null ? void 0 : _a2.includes("/json")) {
        return JSON.stringify(options.body);
      } else if (isString(options.body) || isBlob(options.body) || isFormData(options.body)) {
        return options.body;
      } else {
        return JSON.stringify(options.body);
      }
    }
    return void 0;
  };
  var sendRequest = async (config, options, url, body, formData, headers, onCancel) => {
    const controller = new AbortController();
    const request2 = {
      headers,
      body: body != null ? body : formData,
      method: options.method,
      signal: controller.signal
    };
    if (config.WITH_CREDENTIALS) {
      request2.credentials = config.CREDENTIALS;
    }
    onCancel(() => controller.abort());
    return await fetch(url, request2);
  };
  var getResponseHeader = (response, responseHeader) => {
    if (responseHeader) {
      const content = response.headers.get(responseHeader);
      if (isString(content)) {
        return content;
      }
    }
    return void 0;
  };
  var getResponseBody = async (response) => {
    if (response.status !== 204) {
      try {
        const contentType = response.headers.get("Content-Type");
        if (contentType) {
          const jsonTypes = ["application/json", "application/problem+json"];
          const isJSON = jsonTypes.some((type) => contentType.toLowerCase().startsWith(type));
          const textTypes = ["text/", "application/javascript", "application/xml", "application/yaml"];
          const isText = textTypes.some((type) => contentType.toLowerCase().startsWith(type));
          if (isJSON) {
            return await response.json();
          } else if (isText) {
            return await response.text();
          } else {
            return await response.blob();
          }
        }
      } catch (error) {
        console.error(error);
      }
    }
    return void 0;
  };
  var catchErrorCodes = (options, result) => {
    var _a2, _b;
    const errors = {
      400: "Bad Request",
      401: "Unauthorized",
      403: "Forbidden",
      404: "Not Found",
      500: "Internal Server Error",
      502: "Bad Gateway",
      503: "Service Unavailable",
      ...options.errors
    };
    const error = errors[result.status];
    if (error) {
      throw new ApiError2(options, result, error);
    }
    if (!result.ok) {
      const errorStatus = (_a2 = result.status) != null ? _a2 : "unknown";
      const errorStatusText = (_b = result.statusText) != null ? _b : "unknown";
      const errorBody = (() => {
        try {
          return JSON.stringify(result.body, null, 2);
        } catch (e) {
          return void 0;
        }
      })();
      throw new ApiError2(
        options,
        result,
        `Generic Error: status: ${errorStatus}; status text: ${errorStatusText}; body: ${errorBody}`
      );
    }
  };
  var request = (config, options) => {
    return new CancelablePromise(async (resolve2, reject, onCancel) => {
      try {
        const url = getUrl(config, options);
        const formData = getFormData(options);
        const body = getRequestBody(options);
        const headers = await getHeaders(config, options);
        if (!onCancel.isCancelled) {
          const response = await sendRequest(config, options, url, body, formData, headers, onCancel);
          const responseBody = await getResponseBody(response);
          const responseHeader = getResponseHeader(response, options.responseHeader);
          const result = {
            url,
            ok: response.ok,
            status: response.status,
            statusText: response.statusText,
            body: responseHeader != null ? responseHeader : responseBody,
            headers: response.headers
          };
          catchErrorCodes(options, result);
          resolve2(result.body);
        }
      } catch (error) {
        reject(error);
      }
    });
  };

  // src/generated.ts
  var DEFAULT_MAX_RETRIES2 = 2;
  var DEFAULT_TIMEOUT_MS2 = 3e4;
  function extractMessage(body, fallback) {
    if (body && typeof body === "object" && typeof body.message === "string") {
      return body.message;
    }
    return fallback;
  }
  function extractCode(body) {
    if (body && typeof body === "object" && typeof body.code === "string") {
      return body.code;
    }
    return void 0;
  }
  function extractDetails(body) {
    if (body && typeof body === "object" && "details" in body) {
      return body.details;
    }
    return void 0;
  }
  var GeneratedClientAdapter = class {
    constructor(apiUrl, auth, options = {}) {
      __publicField(this, "apiUrl", apiUrl);
      __publicField(this, "auth", auth);
      __publicField(this, "maxRetries");
      __publicField(this, "timeoutMs");
      __publicField(this, "clientHeader");
      __publicField(this, "budget");
      var _a2, _b;
      this.maxRetries = (_a2 = options.maxRetries) != null ? _a2 : DEFAULT_MAX_RETRIES2;
      this.timeoutMs = (_b = options.timeoutMs) != null ? _b : DEFAULT_TIMEOUT_MS2;
      this.clientHeader = clientHeaderValue(options.client);
      this.budget = retryBudgetFor(auth);
    }
    configure() {
      var _a2;
      OpenAPI.BASE = this.apiUrl;
      OpenAPI.WITH_CREDENTIALS = true;
      OpenAPI.CREDENTIALS = this.auth.isTokenMode ? "omit" : "include";
      OpenAPI.TOKEN = (_a2 = this.auth.getBearerToken()) != null ? _a2 : void 0;
      OpenAPI.HEADERS = async (options) => {
        if (shouldSendClientHeader(this.apiUrl, options.method)) {
          return { [CLIENT_HEADER_NAME]: this.clientHeader };
        }
        return {};
      };
    }
    async request(operation) {
      var _a2, _b, _c, _d, _e;
      await this.auth.ready();
      const { person } = this.auth;
      let renewed = false;
      let send = operation;
      const repeats = this.budget.forRequest();
      for (let attempt = 0; ; attempt++) {
        this.configure();
        const sent = send();
        try {
          const answer = await this.withTimeout(sent);
          repeats.saw(200);
          return answer;
        } catch (error) {
          if (error instanceof ApiError2) {
            repeats.saw(error.status);
            if (sent instanceof CancelablePromise) send = () => request({ ...OpenAPI }, error.request);
            if (isSessionRejection(error.status, extractCode(error.body))) {
              if (!renewed && await this.auth.renewEmbeddedToken()) {
                renewed = true;
                continue;
              }
              this.auth.markUnauthenticated();
            }
            const retryAfter = (_a2 = error.headers) == null ? void 0 : _a2.get("retry-after");
            const retryDelay = retryDelayForStatus(
              error.status,
              (_b = error.request) == null ? void 0 : _b.method,
              attempt,
              this.maxRetries,
              retryAfter
            );
            if (retryDelay !== null && repeats.take(error.status, retryAfter)) {
              await sleep(retryDelay);
              if (this.auth.person === person) continue;
            }
            const refused = apiErrorFromStatus(
              error.status,
              extractMessage(error.body, error.message),
              extractCode(error.body),
              extractDetails(error.body),
              error.body,
              (_c = serverRetryAfterMs(retryAfter)) != null ? _c : void 0
            );
            refused.requestId = (_e = (_d = error.headers) == null ? void 0 : _d.get("x-request-id")) != null ? _e : void 0;
            throw refused;
          }
          throw error;
        }
      }
    }
    /**
     * Enforce a per-attempt timeout on the generated client (which exposes no
     * timeout of its own). The generated operation returns a CancelablePromise;
     * on timeout we cancel it (aborting the underlying fetch) and surface a
     * NetworkError, matching HttpClient.fetchWithTimeout. Non-cancelable or
     * disabled-timeout cases fall through untouched.
     */
    async withTimeout(op) {
      if (this.timeoutMs <= 0 || !(op instanceof CancelablePromise)) {
        return op;
      }
      let timer;
      try {
        return await Promise.race([
          op,
          new Promise((_, reject) => {
            timer = setTimeout(() => {
              op.cancel();
              reject(new NetworkError(`Request timed out after ${this.timeoutMs}ms`));
            }, this.timeoutMs);
          })
        ]);
      } finally {
        if (timer) {
          clearTimeout(timer);
        }
      }
    }
  };

  // src/openapi_client/services/AgentHostService.ts
  var AgentHostService = class {
    /**
     * Create Agent Host Pairing
     * Mint a short-lived pairing code for a machine this user controls.
     *
     * A paired computer is the user's, not a workspace's: nothing here needs an
     * organization. Sharing it happens later, by giving a runtime profile
     * ORGANIZATION scope.
     * @param requestBody
     * @returns AgentHostPairingCreated Successful Response
     * @throws ApiError
     */
    static agentHostPairingCreate(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/me/runtime/agent-host-pairings",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Agent Hosts
     * @returns AgentHostListResponse Successful Response
     * @throws ApiError
     */
    static agentHostList() {
      return request(OpenAPI, {
        method: "GET",
        url: "/me/runtime/agent-hosts"
      });
    }
    /**
     * Revoke Agent Host
     * Revoke a host, invalidating its secret immediately.
     *
     * The secret stops authenticating the moment this commits, but a link opened
     * with it before then is already past authentication. The notice closes it,
     * on whichever replica holds it, instead of leaving it working until the host
     * happens to reconnect.
     * @param hostId
     * @returns AgentHostResponse Successful Response
     * @throws ApiError
     */
    static agentHostRevoke(hostId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/me/runtime/agent-hosts/{host_id}",
        path: {
          "host_id": hostId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Agent Host Harnesses
     * @param hostId
     * @returns AgentHostHarnessListResponse Successful Response
     * @throws ApiError
     */
    static agentHostHarnessesList(hostId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/me/runtime/agent-hosts/{host_id}/harnesses",
        path: {
          "host_id": hostId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/agent-host.ts
  var AgentHostNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    list() {
      return this.client.request(() => AgentHostService.agentHostList());
    }
    createPairing(request2) {
      return this.client.request(() => AgentHostService.agentHostPairingCreate(request2));
    }
    listHarnesses(hostId) {
      return this.client.request(() => AgentHostService.agentHostHarnessesList(hostId));
    }
    revoke(hostId) {
      return this.client.request(() => AgentHostService.agentHostRevoke(hostId));
    }
  };

  // src/openapi_client/services/AgentRuntimeService.ts
  var AgentRuntimeService = class {
    /**
     * Clear the Organization's Default Model
     * @param organizationId
     * @returns void
     * @throws ApiError
     */
    static agentRuntimeDefaultClear(organizationId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/agent-runtime/default",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Set the Organization's Default Model
     * @param organizationId
     * @param requestBody
     * @returns AgentRuntimeConfig Successful Response
     * @throws ApiError
     */
    static agentRuntimeDefaultSet(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/organizations/{organization_id}/agent-runtime/default",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Available Agent Runtime Profiles
     * @param organizationId
     * @param includeDisabled
     * @returns AgentRuntimeProfileListResponse Successful Response
     * @throws ApiError
     */
    static agentRuntimeProfilesList(organizationId, includeDisabled = false) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/agent-runtime/profiles",
        path: {
          "organization_id": organizationId
        },
        query: {
          "include_disabled": includeDisabled
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Agent Runtime Profile
     * @param organizationId
     * @param requestBody
     * @returns AgentRuntimeProfileResponse Successful Response
     * @throws ApiError
     */
    static agentRuntimeProfilesCreate(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/agent-runtime/profiles",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Archive Agent Runtime Profile
     * @param organizationId
     * @param profileId
     * @returns void
     * @throws ApiError
     */
    static agentRuntimeProfilesArchive(organizationId, profileId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}",
        path: {
          "organization_id": organizationId,
          "profile_id": profileId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Agent Runtime Profile
     * @param organizationId
     * @param profileId
     * @returns AgentRuntimeProfileDetailResponse Successful Response
     * @throws ApiError
     */
    static agentRuntimeProfilesGet(organizationId, profileId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}",
        path: {
          "organization_id": organizationId,
          "profile_id": profileId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Agent Runtime Profile
     * @param organizationId
     * @param profileId
     * @param requestBody
     * @returns AgentRuntimeProfileResponse Successful Response
     * @throws ApiError
     */
    static agentRuntimeProfilesUpdate(organizationId, profileId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}",
        path: {
          "organization_id": organizationId,
          "profile_id": profileId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Restore Agent Runtime Profile
     * @param organizationId
     * @param profileId
     * @returns AgentRuntimeProfileResponse Successful Response
     * @throws ApiError
     */
    static agentRuntimeProfilesRestore(organizationId, profileId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}/restore",
        path: {
          "organization_id": organizationId,
          "profile_id": profileId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Test a Saved Model Provider
     * @param organizationId
     * @param profileId
     * @returns AgentRuntimeProfileTestResponse Successful Response
     * @throws ApiError
     */
    static agentRuntimeProfilesTest(organizationId, profileId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}/test",
        path: {
          "organization_id": organizationId,
          "profile_id": profileId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/agent-runtime.ts
  var AgentRuntimeNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    listRuntimes(orgId) {
      return this.listProfiles(orgId);
    }
    listProfiles(orgId, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return AgentRuntimeService.agentRuntimeProfilesList(orgId, (_a2 = options.includeDisabled) != null ? _a2 : false);
        }
      );
    }
    /** Read one profile, including the live harness and host status behind it. */
    getProfile(orgId, profileId) {
      return this.client.request(
        () => AgentRuntimeService.agentRuntimeProfilesGet(orgId, profileId)
      );
    }
    createRuntime(orgId, request2) {
      return this.createProfile(orgId, request2);
    }
    createProfile(orgId, request2) {
      return this.client.request(() => AgentRuntimeService.agentRuntimeProfilesCreate(orgId, request2));
    }
    /**
     * Patch a profile. Send only the fields that changed - a key left out keeps
     * its stored value, which is how a rename avoids resending the API key.
     */
    updateProfile(orgId, profileId, request2) {
      return this.client.request(
        () => AgentRuntimeService.agentRuntimeProfilesUpdate(orgId, profileId, request2)
      );
    }
    /**
     * Archive a profile: it stops appearing in the catalog and cannot be selected
     * for new runs, but is retained and can be restored. There is no hard delete.
     */
    archiveProfile(orgId, profileId) {
      return this.client.request(
        () => AgentRuntimeService.agentRuntimeProfilesArchive(orgId, profileId)
      );
    }
    /** Bring an archived profile back into the catalog. */
    restoreProfile(orgId, profileId) {
      return this.client.request(
        () => AgentRuntimeService.agentRuntimeProfilesRestore(orgId, profileId)
      );
    }
    /**
     * List a saved provider's models and send its default model one short
     * message. `ok` is false with a plain-language `message` when the key is
     * rejected or nothing answers; the provider's own error text is never
     * returned.
     */
    testProfile(orgId, profileId) {
      return this.client.request(
        () => AgentRuntimeService.agentRuntimeProfilesTest(orgId, profileId)
      );
    }
    /**
     * Make an organization-wide model provider what every teammate that names
     * no model runs on. Leave `model_name` out to follow the provider's own
     * default model.
     */
    setOrganizationDefault(orgId, request2) {
      return this.client.request(
        () => AgentRuntimeService.agentRuntimeDefaultSet(orgId, request2)
      );
    }
    /** Stop choosing a model for the organization. */
    clearOrganizationDefault(orgId) {
      return this.client.request(() => AgentRuntimeService.agentRuntimeDefaultClear(orgId));
    }
    /**
     * @deprecated Runtime defaults are now pod config (`default_profile_id`) or
     * organization Agent Runtimes. The backend no longer exposes a global
     * default-runtime mutation endpoint.
     */
    updateDefault(agentRuntime) {
      void agentRuntime;
      return Promise.reject(new Error(
        "agentRuntime.updateDefault is no longer supported. Update pod config.default_profile_id instead."
      ));
    }
  };

  // src/openapi_client/services/AgentsService.ts
  var AgentsService = class {
    /**
     * List Agents
     * List pod-owned agent definitions visible to the current user.
     * @param podId
     * @param pageToken
     * @param limit
     * @param include Extra data to embed. `permissions` attaches each agent's resource grants, resolved for the whole page in one query — without it, a caller that needs grants must call the per-agent permissions endpoint once per row.
     * @returns AgentListResponse Successful Response
     * @throws ApiError
     */
    static agentList(podId, pageToken, limit = 100, include) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/agents",
        path: {
          "pod_id": podId
        },
        query: {
          "page_token": pageToken,
          "limit": limit,
          "include": include
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Agent
     * Create a pod-owned agent definition with runtime, toolsets, and schemas.
     * @param podId
     * @param requestBody
     * @returns AgentActionResponse Successful Response
     * @throws ApiError
     */
    static agentCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/agents",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Agent
     * Delete a pod-owned agent definition by name.
     * @param podId
     * @param agentName
     * @returns AgentMessageResponse Successful Response
     * @throws ApiError
     */
    static agentDelete(podId, agentName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/agents/{agent_name}",
        path: {
          "pod_id": podId,
          "agent_name": agentName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Agent
     * Get one pod-owned agent definition by its stable name.
     * @param podId
     * @param agentName
     * @returns AgentDetailResponse Successful Response
     * @throws ApiError
     */
    static agentGet(podId, agentName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/agents/{agent_name}",
        path: {
          "pod_id": podId,
          "agent_name": agentName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Agent
     * Update an agent definition, including prompt instruction, runtime, toolsets, and schemas.
     * @param podId
     * @param agentName
     * @param requestBody
     * @returns AgentActionResponse Successful Response
     * @throws ApiError
     */
    static agentUpdate(podId, agentName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/agents/{agent_name}",
        path: {
          "pod_id": podId,
          "agent_name": agentName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Agent Resource Permissions
     * Get explicit resource grants assigned to an agent.
     * @param podId
     * @param agentName
     * @returns AgentPermissionsResponse Successful Response
     * @throws ApiError
     */
    static agentPermissionsGet(podId, agentName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/agents/{agent_name}/permissions",
        path: {
          "pod_id": podId,
          "agent_name": agentName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Replace Agent Resource Permissions
     * Replace explicit resource grants assigned to an agent.
     * @param podId
     * @param agentName
     * @param requestBody
     * @returns AgentPermissionsResponse Successful Response
     * @throws ApiError
     */
    static agentPermissionsReplace(podId, agentName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/agents/{agent_name}/permissions",
        path: {
          "pod_id": podId,
          "agent_name": agentName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/agents.ts
  var AgentsNamespace = class {
    constructor(client, podId, conversations) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
      __publicField(this, "conversations", conversations);
      __publicField(this, "permissions", {
        get: (agentName) => this.client.request(() => AgentsService.agentPermissionsGet(this.podId(), agentName)),
        replace: (agentName, payload) => this.client.request(() => AgentsService.agentPermissionsReplace(this.podId(), agentName, payload))
      });
    }
    list(options = {}) {
      return this.client.request(() => {
        var _a2;
        return AgentsService.agentList(this.podId(), options.pageToken, (_a2 = options.limit) != null ? _a2 : 100);
      });
    }
    /**
     * Run an agent on a single message (the `.run` verb, alongside
     * `functions.run` / `datastore.query`). Note the return contract differs:
     * those return the result directly, whereas an agent reply is asynchronous —
     * this opens a fresh conversation, sends `message`, and returns the created
     * conversation (read the reply via `client.conversations.messages.list(conv.id)`).
     * With `stream: true` it returns the SSE stream so you can consume tokens as
     * they arrive.
     */
    async run(agentName, message, options = {}) {
      if (!this.conversations) {
        throw new Error(
          "agents.run requires the conversations namespace \u2014 call it via client.agents.run()."
        );
      }
      const conversations = this.conversations();
      const conversation = await conversations.createForAgent(agentName, {
        title: options.title,
        metadata: options.metadata
      });
      if (options.stream) {
        return conversations.sendMessageStream(
          conversation.id,
          { content: message },
          { signal: options.signal }
        );
      }
      await conversations.messages.send(conversation.id, { content: message });
      return conversation;
    }
    create(payload) {
      return this.client.request(() => AgentsService.agentCreate(this.podId(), payload));
    }
    get(agentName) {
      return this.client.request(() => AgentsService.agentGet(this.podId(), agentName));
    }
    update(agentName, payload) {
      return this.client.request(() => AgentsService.agentUpdate(this.podId(), agentName, payload));
    }
    delete(agentName) {
      return this.client.request(() => AgentsService.agentDelete(this.podId(), agentName));
    }
  };

  // src/namespaces/conversations.ts
  var POD_DEFAULT_AGENT_SELECTOR = "POD_DEFAULT";
  function newClientMessageId() {
    const crypto = globalThis.crypto;
    if (crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
    return `msg-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  }
  function withClientMessageId(payload) {
    var _a2;
    if (payload.client_message_id) return payload;
    const carried = (_a2 = payload.metadata) == null ? void 0 : _a2.client_message_id;
    return {
      ...payload,
      client_message_id: typeof carried === "string" && carried ? carried : newClientMessageId()
    };
  }
  function normalizeConversation(conversation) {
    var _a2, _b, _c, _d, _e;
    if (!conversation) return conversation;
    const record = conversation;
    return {
      ...record,
      model: (_d = (_c = (_b = record.model) != null ? _b : (_a2 = record.agent_runtime) == null ? void 0 : _a2.model_name) != null ? _c : record.model_name) != null ? _d : null,
      status: (_e = record.status) != null ? _e : "waiting"
    };
  }
  function normalizeConversationList(response) {
    var _a2;
    const items = ((_a2 = response.items) != null ? _a2 : []).map((conversation) => normalizeConversation(conversation));
    return {
      ...response,
      items
    };
  }
  function normalizeMessage(message) {
    return message;
  }
  var ConversationsNamespace = class {
    constructor(http, podId) {
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
      __publicField(this, "profileCatalogPromises", /* @__PURE__ */ new Map());
      __publicField(this, "messages", {
        list: (conversationId, options = {}) => {
          var _a2;
          const podId = this.requirePodId(options.pod_id);
          return this.http.request(
            "GET",
            `/pods/${podId}/conversations/${conversationId}/messages`,
            {
              params: {
                page_token: options.page_token,
                before_sequence: options.before_sequence,
                after_sequence: options.after_sequence,
                limit: (_a2 = options.limit) != null ? _a2 : 100
              }
            }
          ).then((response) => {
            var _a3;
            return {
              ...response,
              items: ((_a3 = response.items) != null ? _a3 : []).map(normalizeMessage)
            };
          });
        },
        send: (conversationId, payload, options = {}) => {
          const podId = this.requirePodId(options.pod_id);
          return this.http.request("POST", `/pods/${podId}/conversations/${conversationId}/messages`, {
            body: withClientMessageId(payload)
          });
        }
      });
      __publicField(this, "approvals", {
        list: (conversationId, options = {}) => {
          const podId = this.requirePodId(options.pod_id);
          return this.http.request(
            "GET",
            `/pods/${podId}/conversations/${conversationId}/approvals`
          );
        },
        resolve: (conversationId, approvalId, payload, options = {}) => {
          const podId = this.requirePodId(options.pod_id);
          const body = {
            ...payload,
            decision: payload.decision
          };
          return this.http.request(
            "POST",
            `/pods/${podId}/conversations/${conversationId}/approvals/${approvalId}/decision`,
            { body }
          );
        }
      });
    }
    resolvePodId(explicitPodId) {
      if (typeof explicitPodId === "string") {
        return explicitPodId;
      }
      try {
        return this.podId();
      } catch {
        return void 0;
      }
    }
    requirePodId(explicitPodId) {
      const podId = this.resolvePodId(explicitPodId);
      if (!podId) {
        throw new Error("pod_id is required for this conversation operation.");
      }
      return podId;
    }
    listProfileCatalog(orgId) {
      const key = orgId.trim();
      const existing = this.profileCatalogPromises.get(key);
      if (existing) return existing;
      const request2 = this.http.request(
        "GET",
        `/organizations/${encodeURIComponent(key)}/agent-runtime/profiles`
      );
      this.profileCatalogPromises.set(key, request2);
      return request2;
    }
    modelOptionsFromProfiles(catalog) {
      return catalog.items.flatMap((profile) => {
        var _a2;
        const catalogEntries = (_a2 = profile.model_catalog) != null ? _a2 : [];
        const entries = catalogEntries.length > 0 ? catalogEntries : profile.default_model_name ? [{
          name: profile.default_model_name,
          display_name: null,
          provider_model_name: profile.default_model_name,
          capabilities: [],
          default_model_settings: {},
          metadata: {}
        }] : [];
        return entries.map((model) => {
          var _a3;
          return {
            id: model.name,
            name: (_a3 = model.display_name) != null ? _a3 : model.name,
            agentRuntime: profile,
            agentRuntimeId: profile.id,
            profile,
            profile_id: profile.id,
            harness_kind: profile.derived_harness_kind,
            description: profile.name,
            runtime: {
              profile_id: profile.id,
              model_name: model.name
            }
          };
        });
      });
    }
    async resolveAgentRuntime(agentRuntime, model, harnessKind, profileId) {
      if (agentRuntime || !model) {
        return agentRuntime;
      }
      if (profileId) {
        return {
          profile_id: profileId,
          model_name: model
        };
      }
      void harnessKind;
      return void 0;
    }
    list(options = {}) {
      var _a2;
      const podId = this.requirePodId(options.pod_id);
      return this.http.request("GET", `/pods/${podId}/conversations`, {
        params: {
          agent_name: options.agent_name === null ? POD_DEFAULT_AGENT_SELECTOR : options.agent_name,
          parent_id: options.parent_id,
          type: options.type,
          status: options.status,
          archived: options.archived,
          search: options.search,
          in_channel: options.in_channel,
          limit: (_a2 = options.limit) != null ? _a2 : 20,
          page_token: options.page_token
        }
      }).then(normalizeConversationList);
    }
    listByAgent(agentName, options = {}) {
      return this.list({ ...options, agent_name: agentName });
    }
    listDefault(options = {}) {
      return this.list({ ...options, agent_name: POD_DEFAULT_AGENT_SELECTOR });
    }
    async listModels(options = {}) {
      var _a2;
      const orgId = (_a2 = options.orgId) == null ? void 0 : _a2.trim();
      if (orgId) {
        const catalog = await this.listProfileCatalog(orgId);
        const items = this.modelOptionsFromProfiles(catalog);
        return {
          items,
          limit: items.length,
          next_page_token: null
        };
      }
      return { items: [], limit: 0, next_page_token: null };
    }
    async create(payload = {}) {
      const podId = this.requirePodId(payload.pod_id);
      const { agent_name, harness_kind, model, model_name, pod_id, profile_id, ...requestBody } = payload;
      const agentRuntime = await this.resolveAgentRuntime(
        requestBody.agent_runtime,
        model_name != null ? model_name : model,
        harness_kind,
        profile_id
      );
      const body = {
        ...requestBody,
        agent_name: agent_name != null ? agent_name : void 0,
        agent_runtime: agentRuntime
      };
      void pod_id;
      return this.http.request("POST", `/pods/${podId}/conversations`, {
        body
      }).then(normalizeConversation);
    }
    createForAgent(agentName, payload = {}) {
      return this.create({
        ...payload,
        agent_name: agentName
      });
    }
    /** The GitHub repositories a conversation can be opened in, in this pod:
     *  what `create({ repository })` accepts. `complete` is false when the
     *  installation covers more than are listed; create still takes those. */
    repositories(options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request("GET", `/pods/${podId}/conversations/repositories`);
    }
    get(conversationId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request("GET", `/pods/${podId}/conversations/${conversationId}`).then(normalizeConversation);
    }
    /** What a conversation opened with `repository` has changed in its checkout:
     *  every file that differs from where its branch left the start point --
     *  commits not yet pushed, edits not yet committed -- and its untracked
     *  files, with line counts. `patch: true` adds the unified diff, cut at
     *  `max_patch_bytes` (`truncated` says so).
     *
     *  `state` is `ready` when it was read. Otherwise it says why not:
     *  `no_repository`, `not_checked_out` (the machine answered and holds no
     *  checkout), `machine_unavailable` (the machine is not running and is not
     *  started to answer -- so too before the conversation's first run) or
     *  `elsewhere` (its last run worked on the person's own Mac). A read that
     *  outlives its ceiling is a 504. Only the conversation's owner may read it. */
    changes(conversationId, options = {}) {
      var _a2;
      const podId = this.requirePodId(options.pod_id);
      return this.http.request(
        "GET",
        `/pods/${podId}/conversations/${conversationId}/changes`,
        {
          params: {
            patch: options.patch ? true : void 0,
            max_patch_bytes: (_a2 = options.max_patch_bytes) != null ? _a2 : void 0
          }
        }
      );
    }
    /** What a conversation has cost its owner so far, in US dollars and model
     *  tokens: `totals` over every run, and `runs` (newest first) each with its
     *  own `usage`. A run with `usage: null` reported nothing -- an Agent Host
     *  harness that sends no usage, or a turn not finished yet -- and is counted
     *  in `unreported_run_count`; show the total as incomplete then, not as $0.
     *  Sub-agent conversations are not included: read each one's own. */
    usage(conversationId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request("GET", `/pods/${podId}/conversations/${conversationId}/usage`);
    }
    /** One run of a conversation: its status, output, error and token usage. The
     *  latest run is `last_run_id` on the conversation; a send's is
     *  `agent_run_id` on its answer. */
    run(conversationId, runId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request("GET", `/pods/${podId}/conversations/${conversationId}/runs/${runId}`);
    }
    async update(conversationId, payload, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      const { harness_kind, model, model_name, profile_id, ...requestBody } = payload;
      const agentRuntime = await this.resolveAgentRuntime(
        requestBody.agent_runtime,
        model_name != null ? model_name : model,
        harness_kind,
        profile_id
      );
      const body = {
        ...requestBody,
        agent_runtime: agentRuntime
      };
      return this.http.request("PATCH", `/pods/${podId}/conversations/${conversationId}`, {
        body
      }).then(normalizeConversation);
    }
    sendMessageStream(conversationId, payload, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.stream(`/pods/${podId}/conversations/${conversationId}/messages`, {
        method: "POST",
        body: withClientMessageId(payload),
        signal: options.signal,
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream"
        }
      });
    }
    appendMessage(conversationId, payload, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request(
        "POST",
        `/pods/${podId}/conversations/${conversationId}/messages/append`,
        {
          body: withClientMessageId(payload),
          signal: options.signal
        }
      );
    }
    /**
     * Take back a message sent while a run was working, before the agent has seen
     * it. Rejects with a 409 once a run has read it, or once it is on its way to
     * an Agent Host turn.
     */
    withdrawMessage(conversationId, messageId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request(
        "DELETE",
        `/pods/${podId}/conversations/${conversationId}/messages/${messageId}`,
        { signal: options.signal }
      );
    }
    retryFailedRun(conversationId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request(
        "POST",
        `/pods/${podId}/conversations/${conversationId}/retry`,
        {
          signal: options.signal
        }
      );
    }
    resumeStream(conversationId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.stream(`/pods/${podId}/conversations/${conversationId}/stream`, {
        signal: options.signal,
        params: { agent_run_id: options.agent_run_id },
        headers: {
          Accept: "text/event-stream"
        }
      });
    }
    stopRun(conversationId, options = {}) {
      const podId = this.requirePodId(options.pod_id);
      return this.http.request("POST", `/pods/${podId}/conversations/${conversationId}/stop`, {
        body: {}
      }).then(normalizeConversation);
    }
    /**
     * Questions, approvals and Agent Host permission requests waiting on the
     * caller, across their own conversations in the pod, longest-waiting first.
     * Answer one with `approvals.resolve`, passing its `tool_call_id` as the
     * approval id. Mirrors the Python SDK's `pending_interactions`.
     */
    pendingInteractions(options = {}) {
      var _a2;
      const podId = this.requirePodId(options.pod_id);
      return this.http.request(
        "GET",
        `/pods/${podId}/conversations/pending-interactions`,
        { params: { limit: (_a2 = options.limit) != null ? _a2 : 50, page_token: options.page_token } }
      );
    }
  };

  // src/openapi_client/services/AppsService.ts
  var AppsService = class {
    /**
     * List Apps
     * @param podId
     * @param limit
     * @param pageToken
     * @returns AppListResponse Successful Response
     * @throws ApiError
     */
    static appList(podId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create App
     * @param podId
     * @param requestBody
     * @returns AppDetailResponse Successful Response
     * @throws ApiError
     */
    static appCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/apps",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Save Widget As App
     * Promote a conversation widget into a persisted app.
     *
     * The widget and the app share one source artifact at two lifecycle stages. This
     * fetches the stored fragment, preserves it, and deploys it in the standalone
     * document wrapper (without conversation-only padding or height messaging).
     * @param podId
     * @param requestBody
     * @returns AppDetailResponse Successful Response
     * @throws ApiError
     */
    static appCreateFromWidget(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/apps/from-widget",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete App
     * @param podId
     * @param appName
     * @returns AppMessageResponse Successful Response
     * @throws ApiError
     */
    static appDelete(podId, appName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/apps/{app_name}",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get App
     * @param podId
     * @param appName
     * @returns AppDetailResponse Successful Response
     * @throws ApiError
     */
    static appGet(podId, appName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps/{app_name}",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update App
     * @param podId
     * @param appName
     * @param requestBody
     * @returns AppDetailResponse Successful Response
     * @throws ApiError
     */
    static appUpdate(podId, appName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/apps/{app_name}",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get App Root Asset
     * @param podId
     * @param appName
     * @returns any Successful Response
     * @throws ApiError
     */
    static appAssetRootGet(podId, appName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps/{app_name}/assets",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get App Asset
     * @param podId
     * @param appName
     * @param assetPath
     * @returns any Successful Response
     * @throws ApiError
     */
    static appAssetGet(podId, appName, assetPath) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps/{app_name}/assets/{asset_path}",
        path: {
          "pod_id": podId,
          "app_name": appName,
          "asset_path": assetPath
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Upload App Bundle
     * @param podId
     * @param appName
     * @param formData
     * @returns AppBundleUploadResponse Successful Response
     * @throws ApiError
     */
    static appBundleUpload(podId, appName, formData) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/apps/{app_name}/bundle",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        formData,
        mediaType: "multipart/form-data",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Download App Dist Archive
     * @param podId
     * @param appName
     * @returns binary Zip archive bytes
     * @throws ApiError
     */
    static appDistArchiveGet(podId, appName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps/{app_name}/dist/archive",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List App Releases
     * @param podId
     * @param appName
     * @param limit Max releases to return, up to 200. Page beyond that with `page_token`.
     * @param pageToken `next_page_token` from the previous page.
     * @returns AppReleaseListResponse Successful Response
     * @throws ApiError
     */
    static appReleaseList(podId, appName, limit = 50, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps/{app_name}/releases",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Promote App Release
     * Make an existing release the one this app serves. The release keeps its bytes; only the app's current-release pointer moves.
     * @param podId
     * @param appName
     * @param releaseRef
     * @returns AppDetailResponse Successful Response
     * @throws ApiError
     */
    static appReleasePromote(podId, appName, releaseRef) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/apps/{app_name}/releases/{release_ref}/promote",
        path: {
          "pod_id": podId,
          "app_name": appName,
          "release_ref": releaseRef
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Download App Source Archive
     * @param podId
     * @param appName
     * @returns binary Zip archive bytes
     * @throws ApiError
     */
    static appSourceArchiveGet(podId, appName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/apps/{app_name}/source/archive",
        path: {
          "pod_id": podId,
          "app_name": appName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/browser-location.ts
  var LEMMA_LOCATION_MESSAGE_TYPE = "lemma-location";
  var LEMMA_OPEN_MESSAGE_TYPE = "lemma-open";
  var LEMMA_OPEN_RESULT_MESSAGE_TYPE = "lemma-open-result";
  var MAX_PATH_LENGTH = 512;
  var HOST_ANSWER_TIMEOUT_MS = 1500;
  function normalizeAppPath(value) {
    if (typeof value !== "string" || !value.startsWith("/") || value.length > MAX_PATH_LENGTH) {
      return null;
    }
    const trimmed = value.length > 1 && value.endsWith("/") ? value.slice(0, -1) : value;
    if (trimmed === "/") return "/";
    const segments = trimmed.slice(1).split("/");
    const readable = segments.every(
      (segment) => segment !== "" && segment !== "." && segment !== ".." && !/[?#\\\s]/.test(segment)
    );
    return readable ? `/${segments.join("/")}` : null;
  }
  function isFramedByHost() {
    return typeof window !== "undefined" && window.parent !== window;
  }
  function currentAppPath() {
    var _a2;
    if (typeof window === "undefined") return "/";
    return (_a2 = normalizeAppPath(window.location.pathname)) != null ? _a2 : "/";
  }
  function appAddressAt(url, path) {
    const at = normalizeAppPath(path);
    if (at === null) return null;
    let address;
    try {
      address = new URL(url);
    } catch {
      return null;
    }
    if (address.protocol !== "https:" && address.protocol !== "http:") return null;
    address.pathname = address.pathname.replace(/\/$/, "") + at;
    return address.href;
  }
  function writePath(path, push) {
    const url = path + window.location.search + window.location.hash;
    try {
      if (push) window.history.pushState(window.history.state, "", url);
      else window.history.replaceState(window.history.state, "", url);
    } catch {
    }
  }
  function moveAppTo(path) {
    const next = normalizeAppPath(path);
    if (next === null || typeof window === "undefined") return null;
    if (!isFramedByHost()) {
      if (next !== currentAppPath()) writePath(next, true);
      return next;
    }
    writePath(next, false);
    const message = { type: LEMMA_LOCATION_MESSAGE_TYPE, path: next };
    try {
      window.parent.postMessage(message, "*");
    } catch {
    }
    return next;
  }
  function askHost2(app, path) {
    const id = `open-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    const message = { type: LEMMA_OPEN_MESSAGE_TYPE, id, app, path };
    return new Promise((resolve2) => {
      let settled = false;
      const finish = (took) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        window.removeEventListener("message", hear);
        resolve2(took);
      };
      const hear = (event) => {
        if (event.source !== window.parent) return;
        const data = event.data;
        if (data && typeof data === "object" && data.type === LEMMA_OPEN_RESULT_MESSAGE_TYPE && data.id === id) {
          finish(true);
        }
      };
      const timer = window.setTimeout(() => finish(false), HOST_ANSWER_TIMEOUT_MS);
      window.addEventListener("message", hear);
      try {
        window.parent.postMessage(message, "*");
      } catch {
        finish(false);
      }
    });
  }
  async function openApp(app, path = "/", find) {
    const name = typeof app === "string" ? app.trim() : "";
    const at = normalizeAppPath(path);
    if (!name || at === null || typeof window === "undefined") return false;
    if (isFramedByHost() && await askHost2(name, at)) return true;
    if (isEmbeddedInHost() || !find) return false;
    let url;
    try {
      url = await find(name);
    } catch {
      return false;
    }
    const address = url ? appAddressAt(url, at) : null;
    if (!address) return false;
    window.location.assign(address);
    return true;
  }
  function watchAppPath(listener) {
    if (typeof window === "undefined") return () => void 0;
    const fromHost = (event) => {
      if (event.source !== window.parent || !isFramedByHost()) return;
      const data = event.data;
      if (!data || typeof data !== "object" || data.type !== LEMMA_LOCATION_MESSAGE_TYPE) return;
      const path = normalizeAppPath(data.path);
      if (path === null) return;
      writePath(path, false);
      listener(path);
    };
    const popped = () => listener(currentAppPath());
    window.addEventListener("message", fromHost);
    window.addEventListener("popstate", popped);
    return () => {
      window.removeEventListener("message", fromHost);
      window.removeEventListener("popstate", popped);
    };
  }

  // src/namespaces/apps.ts
  var AppsNamespace = class {
    constructor(client, http, podId) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
      __publicField(this, "assets", {
        get: (name, path) => this.http.request("GET", `/pods/${this.podId()}/apps/${name}/assets${path ? `/${path.replace(/^\/+/, "")}` : ""}`)
      });
      __publicField(this, "bundle", {
        upload: (name, payload) => this.client.request(() => AppsService.appBundleUpload(this.podId(), name, payload))
      });
      __publicField(this, "source", {
        download: (name) => this.http.requestBytes("GET", `/pods/${this.podId()}/apps/${name}/source/archive`)
      });
      __publicField(this, "dist", {
        download: (name) => this.http.requestBytes("GET", `/pods/${this.podId()}/apps/${name}/dist/archive`)
      });
    }
    list(options = {}) {
      return this.client.request(() => {
        var _a2;
        return AppsService.appList(this.podId(), (_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
      });
    }
    create(payload) {
      return this.client.request(() => AppsService.appCreate(this.podId(), payload));
    }
    get(name) {
      return this.client.request(() => AppsService.appGet(this.podId(), name));
    }
    update(name, payload) {
      return this.client.request(() => AppsService.appUpdate(this.podId(), name, payload));
    }
    delete(name) {
      return this.client.request(() => AppsService.appDelete(this.podId(), name));
    }
    /**
     * Open another app of this Lemma at `path` (`/` is its one screen). Inside
     * Lemma the host switches to it; on its own in a tab, the page goes to that
     * app's address. Resolves false when it could not be opened.
     */
    open(name, path = "/") {
      return openApp(name, path, async (app) => (await this.get(app)).url);
    }
    /** Promote a conversation widget into a persisted app (save as app). */
    createFromWidget(payload) {
      return this.http.request("POST", `/pods/${this.podId()}/apps/from-widget`, {
        body: payload
      });
    }
    /** One page of this app's release history, newest first. */
    releases(name, options) {
      return this.client.request(
        () => AppsService.appReleaseList(this.podId(), name, options == null ? void 0 : options.limit, options == null ? void 0 : options.pageToken)
      );
    }
    /**
     * Every release this app has had, newest first, paged to exhaustion.
     *
     * The endpoint answers a page now, and retention keeps a pruned release's row
     * -- so an app deployed daily has history past the first page, and a live
     * release can itself be on a later one. Anything that has to be complete
     * wants this rather than `releases`.
     */
    async allReleases(name, pageSize = 200) {
      var _a2;
      const items = [];
      let pageToken;
      const seen = /* @__PURE__ */ new Set();
      for (; ; ) {
        const page = await this.releases(name, { limit: pageSize, pageToken });
        items.push(...(_a2 = page.items) != null ? _a2 : []);
        pageToken = page.next_page_token;
        if (typeof pageToken !== "string" || !pageToken) return items;
        if (seen.has(pageToken)) {
          throw new Error(`Release pages for app "${name}" repeated page token "${pageToken}"; stopping.`);
        }
        seen.add(pageToken);
      }
    }
    /**
     * Make an existing release the one this app serves. `releaseRef` is the
     * release number ("7" or "v7") or a prefix of its dist digest. No bytes move
     * -- the app's current-release pointer does.
     */
    promoteRelease(name, releaseRef) {
      return this.client.request(() => AppsService.appReleasePromote(this.podId(), name, releaseRef));
    }
  };

  // src/openapi_client/services/FilesService.ts
  var FilesService = class {
    /**
     * List Files
     * @param podId
     * @param directoryPath
     * @param limit
     * @param pageToken
     * @returns FileListResponse Successful Response
     * @throws ApiError
     */
    static fileList(podId, directoryPath = "/", limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files",
        path: {
          "pod_id": podId
        },
        query: {
          "directory_path": directoryPath,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Upload File
     * @param podId
     * @param formData
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileUpload(podId, formData) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/files",
        path: {
          "pod_id": podId
        },
        formData,
        mediaType: "multipart/form-data",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete File Or Folder
     * @param podId
     * @param path
     * @returns void
     * @throws ApiError
     */
    static fileDelete(podId, path) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/files/by-path",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get File
     * @param podId
     * @param path
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileGet(podId, path) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/by-path",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update File
     * @param podId
     * @param formData
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileUpdate(podId, formData) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/datastore/files/by-path",
        path: {
          "pod_id": podId
        },
        formData,
        mediaType: "multipart/form-data",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Detach Document Markdown
     * Remove a document's user-provided markdown so it reverts to extraction.
     * @param podId
     * @param path
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileMarkdownDetach(podId, path) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/files/by-path/markdown",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Attach Document Markdown
     * Attach user-authored markdown and referenced images to a document.
     *
     * The source file remains unchanged; the markdown is indexed for agent use.
     * @param podId
     * @param formData
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileMarkdownAttach(podId, formData) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/datastore/files/by-path/markdown",
        path: {
          "pod_id": podId
        },
        formData,
        mediaType: "multipart/form-data",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Retry File Processing
     * Queue a document whose processing failed to be read and indexed again, with a fresh retry budget. A file that did not fail is returned unchanged.
     * @param podId
     * @param path
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileRetryProcessing(podId, path) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/files/by-path/retry-processing",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List a document's derived child files
     * @param podId
     * @param path
     * @returns FileChildrenResponse Successful Response
     * @throws ApiError
     */
    static fileChildrenList(podId, path) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/children",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Fetch a document's child artifact by path
     * @param podId
     * @param path Child path, e.g. /folder/report.pdf/document.md, /folder/report.pdf/image_0.png, or /folder/report.pdf/pages/page_0001.jpg
     * @param pageStart
     * @param pageEnd
     * @returns binary File bytes
     * @throws ApiError
     */
    static fileChildGet(podId, path, pageStart, pageEnd) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/children/content",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path,
          "page_start": pageStart,
          "page_end": pageEnd
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Download File
     * @param podId
     * @param path
     * @returns binary File bytes
     * @throws ApiError
     */
    static fileDownload(podId, path) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/download",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Folder
     * @param podId
     * @param requestBody
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileFolderCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/files/folders",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Search Files
     * @param podId
     * @param requestBody
     * @returns FileSearchResponse Successful Response
     * @throws ApiError
     */
    static fileSearch(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/files/search",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create a public, hit-capped signed URL for a file
     * @param podId
     * @param path
     * @param requestBody
     * @returns FileSignedUrlResponse Successful Response
     * @throws ApiError
     */
    static fileSignedUrl(podId, path, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/files/signed-url",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List this pod's public signed URLs
     * @param podId
     * @param includeDead Also list links that have expired or been revoked.
     * @param limit Links per page.
     * @param pageToken `next_page_token` from the previous page.
     * @returns SignedUrlListResponse Successful Response
     * @throws ApiError
     */
    static fileSignedUrlList(podId, includeDead = false, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/signed-urls",
        path: {
          "pod_id": podId
        },
        query: {
          "include_dead": includeDead,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Revoke a public signed URL
     * Kill a link now rather than waiting out its expiry.
     *
     * Answers 200 either way: a code that is already dead, or was never this
     * pod's, is reported as ``revoked: false`` rather than 404, so that a caller
     * cleaning up cannot use this endpoint to discover which codes exist.
     * @param podId
     * @param code
     * @returns SignedUrlRevokeResponse Successful Response
     * @throws ApiError
     */
    static fileSignedUrlRevoke(podId, code) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/files/signed-urls/{code}",
        path: {
          "pod_id": podId,
          "code": code
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Directory Tree
     * @param podId
     * @param rootPath
     * @param filesPerDirectory
     * @returns DirectoryTreeResponse Successful Response
     * @throws ApiError
     */
    static fileTree(podId, rootPath = "/", filesPerDirectory = 3) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/tree",
        path: {
          "pod_id": podId
        },
        query: {
          "root_path": rootPath,
          "files_per_directory": filesPerDirectory
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get a short-lived URL for a file
     * @param podId
     * @param path
     * @returns FileUrlResponse Successful Response
     * @throws ApiError
     */
    static fileUrl(podId, path) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/url",
        path: {
          "pod_id": podId
        },
        query: {
          "path": path
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get File by ID
     * Read one file by its id.
     *
     * Files were addressable only by path, which forced share links to carry one —
     * and a personal path is the alias ``/me``, resolved against *whoever is
     * asking*. A link to ``/me/notes.md`` therefore pointed at the recipient's own
     * file: a 404 that reads as "deleted", or, on a name collision, silently the
     * wrong document. An id means the same file for everyone, and survives renames
     * and moves besides.
     * @param podId
     * @param fileId
     * @returns FileDetailResponse Successful Response
     * @throws ApiError
     */
    static fileGetById(podId, fileId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/files/{file_id}",
        path: {
          "pod_id": podId,
          "file_id": fileId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/files.ts
  function trimLeadingSlashes(value) {
    let start = 0;
    while (start < value.length && value[start] === "/") {
      start += 1;
    }
    return value.slice(start);
  }
  function trimTrailingSlashes(value) {
    let end = value.length;
    while (end > 0 && value[end - 1] === "/") {
      end -= 1;
    }
    return value.slice(0, end);
  }
  function joinDatastorePath(basePath, leaf) {
    const normalizedLeaf = trimLeadingSlashes(leaf);
    const trimmedBase = (basePath != null ? basePath : "/").trim();
    const normalizedBase = trimmedBase.length > 0 ? trimmedBase : "/";
    if (normalizedBase === "/") {
      return `/${normalizedLeaf}`;
    }
    return `${trimTrailingSlashes(normalizedBase)}/${normalizedLeaf}`;
  }
  function getDirectoryPath(path) {
    const normalized = path.trim();
    if (!normalized || normalized === "/") {
      return "/";
    }
    const withoutTrailing = trimTrailingSlashes(normalized);
    const index = withoutTrailing.lastIndexOf("/");
    if (index <= 0) {
      return "/";
    }
    return withoutTrailing.slice(0, index);
  }
  function getBaseName(path) {
    const normalized = trimTrailingSlashes(path.trim());
    const index = normalized.lastIndexOf("/");
    if (index === -1) {
      return normalized;
    }
    return normalized.slice(index + 1);
  }
  var FilesNamespace = class {
    constructor(client, http, podId) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
      __publicField(this, "folder", {
        create: (name, options = {}) => {
          var _a2;
          const payload = {
            path: joinDatastorePath((_a2 = options.directoryPath) != null ? _a2 : options.parentId, name),
            description: options.description
          };
          return this.client.request(() => FilesService.fileFolderCreate(this.podId(), payload));
        }
      });
      // Derived child files of a processed document (converted markdown, extracted
      // figures, and on-demand page renders), addressed by `<file-path>/<artifact>`.
      __publicField(this, "children", {
        list: (path) => this.client.request(() => FilesService.fileChildrenList(this.podId(), path)),
        content: (childPath, options = {}) => {
          const params = new URLSearchParams({ path: childPath });
          if (options.pageStart != null) params.set("page_start", String(options.pageStart));
          if (options.pageEnd != null) params.set("page_end", String(options.pageEnd));
          return this.http.requestBytes(
            "GET",
            `/pods/${this.podId()}/datastore/files/children/content?${params.toString()}`
          );
        },
        markdown: (path, options = {}) => this.children.content(`${path}/document.md`, options)
      });
      // Bring-your-own markdown: replace a document's agent-facing `document.md`
      // (and its referenced images) with a user-authored version, or drop it to
      // revert to extraction. `attach` applies to non-markdown documents (PDF,
      // Word, HTML, …); companion images are named to match the markdown's
      // `![](fig.png)` references and served as sibling child artifacts.
      __publicField(this, "markdown", {
        attach: (path, markdown, options = {}) => {
          const formData = {
            path,
            data: markdown,
            images: options.images
          };
          return this.client.request(
            () => FilesService.fileMarkdownAttach(this.podId(), formData)
          );
        },
        detach: (path) => this.client.request(() => FilesService.fileMarkdownDetach(this.podId(), path))
      });
    }
    list(options = {}) {
      var _a2, _b;
      const directoryPath = (_b = (_a2 = options.directoryPath) != null ? _a2 : options.parentId) != null ? _b : "/";
      return this.client.request(() => {
        var _a3;
        return FilesService.fileList(
          this.podId(),
          directoryPath,
          (_a3 = options.limit) != null ? _a3 : 100,
          options.pageToken
        );
      });
    }
    get(path) {
      return this.client.request(() => FilesService.fileGet(this.podId(), path));
    }
    /** Queue a document whose processing failed to be read again. A file that
     *  did not fail is returned unchanged. */
    retryProcessing(path) {
      return this.client.request(() => FilesService.fileRetryProcessing(this.podId(), path));
    }
    /**
     * Read a file by id.
     *
     * Prefer this over {@link get} for anything that outlives the current view —
     * a share link, a bookmark, a stored reference. A path is not stable: `/me/…`
     * is an alias resolved against *whoever is asking*, so the same path is a
     * different file for a different person, and any path breaks on rename.
     */
    getById(fileId) {
      return this.client.request(() => FilesService.fileGetById(this.podId(), fileId));
    }
    /**
     * URLs for a file: a short-lived download `url` plus a permanent
     * authenticated `app_url` deep-link that opens the file in the Lemma
     * frontend (the viewer must be a signed-in pod member).
     */
    getUrl(path) {
      return this.client.request(() => FilesService.fileUrl(this.podId(), path));
    }
    /**
     * Mint a public, hit-capped short signed URL (no login needed to open).
     * Expires after `expiresSeconds` (default 24h, max 7d) and serves the file
     * at most `maxHits` times (default 200, max 1000); a value outside either
     * range is rejected with a 422. Use it to share a file outside the pod
     * without unbounded egress.
     */
    createSignedUrl(path, options = {}) {
      const body = {
        expires_seconds: options.expiresSeconds,
        max_hits: options.maxHits
      };
      return this.client.request(() => FilesService.fileSignedUrl(this.podId(), path, body));
    }
    /**
     * The public signed URLs *you* minted and may still read, newest first —
     * scoped to the caller rather than the pod, because each row carries the
     * `code`, which is the whole capability.
     *
     * Paged: a response with `next_cursor` set has more, so pass it back as
     * `cursor` and keep going until it is null. A link you do not list is one you
     * cannot revoke. `includeDead` also returns expired, revoked and spent links,
     * which are kept for a grace period.
     */
    listSignedUrls(options = {}) {
      return this.client.request(
        () => {
          var _a2, _b, _c;
          return FilesService.fileSignedUrlList(
            this.podId(),
            (_a2 = options.includeDead) != null ? _a2 : false,
            (_b = options.limit) != null ? _b : 100,
            (_c = options.cursor) != null ? _c : null
          );
        }
      );
    }
    /**
     * Kill a public signed URL now rather than waiting out its expiry. `revoked`
     * is false when the code was already dead or was never this pod's — reported
     * rather than thrown, so a cleanup pass cannot use this to discover codes.
     */
    revokeSignedUrl(code) {
      return this.client.request(() => FilesService.fileSignedUrlRevoke(this.podId(), code));
    }
    delete(path) {
      return this.client.request(() => FilesService.fileDelete(this.podId(), path));
    }
    search(query, options = {}) {
      return this.client.request(() => {
        var _a2, _b;
        return FilesService.fileSearch(this.podId(), {
          query,
          limit: (_a2 = options.limit) != null ? _a2 : 10,
          scope_mode: options.scopeMode,
          scope_path: options.scopePath,
          search_method: (_b = options.searchMethod) != null ? _b : "HYBRID" /* HYBRID */
        });
      });
    }
    download(path) {
      const encodedPath = encodeURIComponent(path);
      return this.http.requestBytes(
        "GET",
        `/pods/${this.podId()}/datastore/files/download?path=${encodedPath}`
      );
    }
    tree(options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return FilesService.fileTree(
            this.podId(),
            (_a2 = options.rootPath) != null ? _a2 : "/",
            (_b = options.filesPerDirectory) != null ? _b : 3
          );
        }
      );
    }
    upload(file, options = {}) {
      var _a2, _b, _c, _d;
      const payload = {
        data: file,
        name: (_a2 = options.name) != null ? _a2 : file instanceof File ? file.name : void 0,
        description: options.description,
        directory_path: (_c = (_b = options.directoryPath) != null ? _b : options.parentId) != null ? _c : "/",
        search_enabled: (_d = options.searchEnabled) != null ? _d : true
      };
      return this.client.request(() => FilesService.fileUpload(this.podId(), payload));
    }
    update(path, options = {}) {
      var _a2, _b, _c;
      const targetDirectory = (_a2 = options.directoryPath) != null ? _a2 : options.parentId;
      const resolvedNewPath = (_c = (_b = options.newPath) != null ? _b : options.name ? joinDatastorePath(targetDirectory != null ? targetDirectory : getDirectoryPath(path), options.name) : void 0) != null ? _c : targetDirectory ? joinDatastorePath(targetDirectory, getBaseName(path)) : void 0;
      const payload = {
        path,
        data: options.file,
        description: options.description,
        new_path: resolvedNewPath,
        search_enabled: options.searchEnabled,
        visibility: options.visibility
      };
      return this.client.request(() => FilesService.fileUpdate(this.podId(), payload));
    }
  };

  // src/openapi_client/services/FunctionsService.ts
  var FunctionsService = class {
    /**
     * List Functions
     * List all functions in a pod
     * @param podId
     * @param limit
     * @param pageToken
     * @param include Extra data to embed. `permissions` attaches each function's resource grants, resolved for the whole page in one query — without it, a caller that needs grants must call the per-function permissions endpoint once per row.
     * @returns FunctionListResponse Successful Response
     * @throws ApiError
     */
    static functionList(podId, limit = 100, pageToken, include) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken,
          "include": include
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Function
     * Create a new function in a pod. Do not send input_schema, output_schema, or config_schema; the platform derives those schemas from the function code and returns them in the response.
     * @param podId
     * @param requestBody
     * @returns FunctionActionResponse Successful Response
     * @throws ApiError
     */
    static functionCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/functions",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Function
     * Delete a function
     * @param podId
     * @param functionName
     * @returns FunctionMessageResponse Successful Response
     * @throws ApiError
     */
    static functionDelete(podId, functionName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/functions/{function_name}",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Function
     * Get a function by name
     * @param podId
     * @param functionName
     * @returns FunctionDetailResponse Successful Response
     * @throws ApiError
     */
    static functionGet(podId, functionName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions/{function_name}",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Function
     * Update a function. When code is supplied, the platform re-derives the function input_schema and output_schema and returns the refreshed function.
     * @param podId
     * @param functionName
     * @param requestBody
     * @returns FunctionActionResponse Successful Response
     * @throws ApiError
     */
    static functionUpdate(podId, functionName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/functions/{function_name}",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Open a Function to Contacts
     * Let a contact's conversation call this function, or stop it. A contact holds no grant and the run acts for no member: it runs as the function itself, held to its own grants, and is told the asking contact as `contact_id`, which its input schema must declare. Takes pod settings permission and either owning the function or administering the pod.
     * @param podId
     * @param functionName
     * @param requestBody
     * @returns FunctionResponse Successful Response
     * @throws ApiError
     */
    static functionContactsUpdate(podId, functionName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/functions/{function_name}/contacts",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Function Resource Permissions
     * Get explicit resource grants assigned to a function.
     * @param podId
     * @param functionName
     * @returns FunctionPermissionsResponse Successful Response
     * @throws ApiError
     */
    static functionPermissionsGet(podId, functionName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions/{function_name}/permissions",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Replace Function Resource Permissions
     * Replace explicit resource grants assigned to a function.
     * @param podId
     * @param functionName
     * @param requestBody
     * @returns FunctionPermissionsResponse Successful Response
     * @throws ApiError
     */
    static functionPermissionsReplace(podId, functionName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/functions/{function_name}/permissions",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Function Revisions
     * List the built revisions of a function, newest first.
     * @param podId
     * @param functionName
     * @param limit Max revisions to return, up to 200. Page beyond that with `page_token`.
     * @param pageToken `next_page_token` from the previous page.
     * @returns FunctionRevisionListResponse Successful Response
     * @throws ApiError
     */
    static functionRevisionList(podId, functionName, limit = 50, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions/{function_name}/revisions",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Function Revision
     * Read one revision, including its source and the schemas its code implements. A revision may be addressed by number ('r12') or hash.
     * @param podId
     * @param functionName
     * @param revisionRef
     * @returns FunctionRevisionResponse Successful Response
     * @throws ApiError
     */
    static functionRevisionGet(podId, functionName, revisionRef) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions/{function_name}/revisions/{revision_ref}",
        path: {
          "pod_id": podId,
          "function_name": functionName,
          "revision_ref": revisionRef
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Promote Function Revision
     * Make an existing revision the live one. Its input/output/config schemas are restored with it, since they are the contract its code implements.
     * @param podId
     * @param functionName
     * @param revisionRef
     * @returns FunctionRevisionPromoteResponse Successful Response
     * @throws ApiError
     */
    static functionRevisionPromote(podId, functionName, revisionRef) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/functions/{function_name}/revisions/{revision_ref}/promote",
        path: {
          "pod_id": podId,
          "function_name": functionName,
          "revision_ref": revisionRef
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Runs
     * List runs for a function
     * @param podId
     * @param functionName
     * @param limit
     * @param pageToken
     * @returns FunctionRunListResponse Successful Response
     * @throws ApiError
     */
    static functionRunList(podId, functionName, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions/{function_name}/runs",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Execute Function
     * Execute a function. By default the call waits for the run to finish. With `wait: false` it answers 202 with the queued run at once; read it back with Get Function Run until its status is final.
     * @param podId
     * @param functionName
     * @param requestBody
     * @returns FunctionRunResponse Successful Response
     * @throws ApiError
     */
    static functionRun(podId, functionName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/functions/{function_name}/runs",
        path: {
          "pod_id": podId,
          "function_name": functionName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Run
     * Get a specific function run
     * @param podId
     * @param functionName
     * @param runId
     * @returns FunctionRunResponse Successful Response
     * @throws ApiError
     */
    static functionRunGet(podId, functionName, runId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/functions/{function_name}/runs/{run_id}",
        path: {
          "pod_id": podId,
          "function_name": functionName,
          "run_id": runId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/functions.ts
  var FUNCTION_RUN_MAX_POLL_MS = 5e3;
  var FAILED_STATUSES = /* @__PURE__ */ new Set(["FAILED", "CANCELLED"]);
  var FunctionsNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
      __publicField(this, "permissions", {
        get: (name) => this.client.request(() => FunctionsService.functionPermissionsGet(this.podId(), name)),
        replace: (name, payload) => this.client.request(() => FunctionsService.functionPermissionsReplace(this.podId(), name, payload))
      });
      __publicField(this, "revisions", {
        /** One page of this function's built revisions, newest first. */
        list: (name, options) => this.client.request(
          () => FunctionsService.functionRevisionList(
            this.podId(),
            name,
            options == null ? void 0 : options.limit,
            options == null ? void 0 : options.pageToken
          )
        ),
        /** Every revision, newest first, paged to exhaustion. See `apps.allReleases`. */
        listAll: async (name, pageSize = 200) => {
          var _a2;
          const items = [];
          let pageToken;
          const seen = /* @__PURE__ */ new Set();
          for (; ; ) {
            const page = await this.revisions.list(name, { limit: pageSize, pageToken });
            items.push(...(_a2 = page.items) != null ? _a2 : []);
            pageToken = page.next_page_token;
            if (typeof pageToken !== "string" || !pageToken) return items;
            if (seen.has(pageToken)) {
              throw new Error(`Revision pages for function "${name}" repeated page token "${pageToken}"; stopping.`);
            }
            seen.add(pageToken);
          }
        },
        /** One revision, with its source and the schemas its code implements. */
        get: (name, revisionRef) => this.client.request(() => FunctionsService.functionRevisionGet(this.podId(), name, revisionRef)),
        /**
         * Make an existing revision live. Its schemas are restored with it, since
         * they are the contract its code implements; the response reports whether
         * that contract differs from the one that was live.
         */
        promote: (name, revisionRef) => this.client.request(() => FunctionsService.functionRevisionPromote(this.podId(), name, revisionRef))
      });
      __publicField(this, "runs", {
        /**
         * Run a function and wait for its finished run. The run is queued and read
         * back rather than held open in one request, which a proxy in front of the
         * API cuts while the run goes on. Waits for every run, a JOB's included,
         * up to `timeoutMs` (default: no limit). Throws `FunctionRunFailedError`
         * -- carrying the run, its error and its logs -- when it finished FAILED or
         * CANCELLED.
         */
        create: async (name, options = {}) => {
          const started = await this.queue(name, options);
          const status = normalizeRunStatus(started.status);
          if (isTerminalFunctionStatus(status)) {
            if (status && FAILED_STATUSES.has(status)) throw new FunctionRunFailedError(started);
            return started;
          }
          return this.runs.wait(name, started.id, { timeoutMs: options.timeoutMs, signal: options.signal });
        },
        /** Queue a run and return at once, still pending -- for a run that may
         *  outlast the caller's connection. Follow it with `runs.wait`. */
        start: (name, options = {}) => this.queue(name, options),
        /**
         * Read a run back until it finishes, and return it. Throws
         * `FunctionRunFailedError` when it finished FAILED or CANCELLED, and an
         * `Error` named `TimeoutError` when `timeoutMs` passes
         * first (the run goes on).
         */
        wait: async (name, runId, options = {}) => {
          var _a2, _b, _c, _d;
          const startedAt = Date.now();
          for (let attempt = 0; ; attempt++) {
            (_a2 = options.signal) == null ? void 0 : _a2.throwIfAborted();
            const run = await this.runs.get(name, runId);
            (_b = options.signal) == null ? void 0 : _b.throwIfAborted();
            (_c = options.onRun) == null ? void 0 : _c.call(options, run);
            const status = normalizeRunStatus(run.status);
            if (isTerminalFunctionStatus(status)) {
              if (status && FAILED_STATUSES.has(status)) throw new FunctionRunFailedError(run);
              return run;
            }
            let delay = functionRunPollDelay(attempt, (_d = options.maxPollIntervalMs) != null ? _d : FUNCTION_RUN_MAX_POLL_MS);
            if (options.timeoutMs !== void 0) {
              const remaining = options.timeoutMs - (Date.now() - startedAt);
              if (remaining <= 0) {
                const timedOut = new Error(`Function run ${runId} did not finish within ${options.timeoutMs}ms`);
                timedOut.name = "TimeoutError";
                throw timedOut;
              }
              delay = Math.min(delay, remaining);
            }
            await sleep(delay, options.signal);
          }
        },
        list: (name, params = {}) => this.client.request(() => {
          var _a2;
          return FunctionsService.functionRunList(this.podId(), name, (_a2 = params.limit) != null ? _a2 : 100, params.pageToken);
        }),
        get: (name, runId) => this.client.request(() => FunctionsService.functionRunGet(this.podId(), name, runId))
      });
    }
    list(options = {}) {
      return this.client.request(() => {
        var _a2;
        return FunctionsService.functionList(this.podId(), (_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
      });
    }
    create(payload) {
      return this.client.request(() => FunctionsService.functionCreate(this.podId(), payload));
    }
    get(name) {
      return this.client.request(() => FunctionsService.functionGet(this.podId(), name));
    }
    update(name, payload) {
      return this.client.request(() => FunctionsService.functionUpdate(this.podId(), name, payload));
    }
    delete(name) {
      return this.client.request(() => FunctionsService.functionDelete(this.podId(), name));
    }
    /** Let a contact's conversation call this function, or stop it. It runs as its
     *  owner's runs do, held to its own grants, and is told the asking contact as
     *  `contact_id` in its input. */
    setContactsInvoke(name, enabled) {
      return this.client.request(
        () => FunctionsService.functionContactsUpdate(this.podId(), name, { contacts_invoke: enabled })
      );
    }
    /** Run a function and wait for its finished run — alias for
     *  `functions.runs.create`, matching the Python SDK's `functions.run`. */
    run(name, options = {}) {
      return this.runs.create(name, options);
    }
    /** Queue a run (`wait: false`) and return it as the server answered. */
    async queue(name, options) {
      const payload = {
        input_data: options.input,
        // Runs a specific built revision instead of the live one. Requires
        // function.update -- running a superseded build is an authoring
        // action, not an execution one.
        revision: options.revision
      };
      try {
        return await this.client.request(
          () => FunctionsService.functionRun(this.podId(), name, { ...payload, wait: false })
        );
      } catch (error) {
        if (!(error instanceof ApiError) || error.statusCode !== 422 || !mentionsWait(error)) throw error;
        return this.client.request(() => FunctionsService.functionRun(this.podId(), name, payload));
      }
    }
  };
  function mentionsWait(error) {
    var _a2;
    return `${error.message} ${JSON.stringify((_a2 = error.details) != null ? _a2 : null)}`.includes("wait");
  }

  // src/openapi_client/services/IconsService.ts
  var IconsService = class {
    /**
     * Upload Icon
     * Upload an image asset and receive a public icon URL.
     * @param formData
     * @returns IconUploadResponse Successful Response
     * @throws ApiError
     */
    static iconUpload(formData) {
      return request(OpenAPI, {
        method: "POST",
        url: "/icons/upload",
        formData,
        mediaType: "multipart/form-data"
      });
    }
    /**
     * Get Public Icon
     * Fetch a previously uploaded public icon asset.
     * @param iconPath
     * @returns any Successful Response
     * @throws ApiError
     */
    static iconPublicGet(iconPath) {
      return request(OpenAPI, {
        method: "GET",
        url: "/public/icons/{icon_path}",
        path: {
          "icon_path": iconPath
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/icons.ts
  var IconsNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    upload(file) {
      const payload = {
        file
      };
      return this.client.request(() => IconsService.iconUpload(payload));
    }
    getPublic(iconPath) {
      return this.client.request(() => IconsService.iconPublicGet(iconPath));
    }
  };

  // src/openapi_client/services/ConnectorsService.ts
  var ConnectorsService = class {
    /**
     * List Connectors
     * Get all active connectors available for connector
     * @param limit
     * @param pageToken
     * @returns ConnectorListResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorList(limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/connectors",
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * OAuth Callback
     * Handle OAuth callback and complete account connection. This endpoint is public and uses the state parameter for security.
     *
     * A browser is redirected back into the app (303) carrying the outcome as query parameters: `connect` is one of `connected`, `install_required`, `pending_approval`, `install_received` or `error`. Pass `format=json` (or an `Accept` header of `application/json` without `text/html`) to receive the account as JSON instead.
     * @param error
     * @param format Set to `json` to receive the account instead of a redirect.
     * @returns any The connected account, when JSON was requested.
     * @throws ApiError
     */
    static connectorOauthCallback(error, format) {
      return request(OpenAPI, {
        method: "GET",
        url: "/connectors/connect-requests/oauth/callback",
        query: {
          "error": error,
          "format": format
        },
        errors: {
          303: `Redirect back into the app with the outcome.`,
          307: `Successful Response`,
          400: `The provider rejected the authorization, or the callback carried no usable state.`,
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Connector
     * Get a specific connector by ID along with its operation catalog
     * @param connectorId
     * @returns ConnectorDetailResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorGet(connectorId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/connectors/{connector_id}",
        path: {
          "connector_id": connectorId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Connector Skill
     * Get the skill guide markdown for a connector. Pass `kind=http` or `kind=composio` to get kind-specific instructions when the app supports both. Falls back to the generic doc if no kind-specific file exists. Returns 404 if no skill doc has been generated yet.
     * @param connectorId
     * @param kind Kind override, e.g. http or composio
     * @returns ConnectorSkillResponse Successful Response
     * @throws ApiError
     */
    static connectorSkillGet(connectorId, kind) {
      return request(OpenAPI, {
        method: "GET",
        url: "/connectors/{connector_id}/skill",
        path: {
          "connector_id": connectorId
        },
        query: {
          "kind": kind
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Where One Of My Accounts Is Used
     * @param accountId
     * @returns AccountPodUsageResponse Successful Response
     * @throws ApiError
     */
    static connectorAccountPods(accountId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/me/connectors/accounts/{account_id}/pods",
        path: {
          "account_id": accountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Search Connector Operations Across Installs
     * Search operations across every connector installed in the org. Each hit carries the `auth_config` to execute it against, so a caller that knows what it wants to do — but not which connector provides it — needs one request instead of one per install.
     * @param organizationId
     * @param query
     * @param limit
     * @returns OperationDiscoverResponse Successful Response
     * @throws ApiError
     */
    static connectorOperationSearch(organizationId, query, limit = 100) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connector-operations",
        path: {
          "organization_id": organizationId
        },
        query: {
          "query": query,
          "limit": limit
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Accounts
     * Get all connected accounts for the current user. Optionally filter by connector_id or connector_name
     * @param organizationId
     * @param connectorId
     * @param limit
     * @param pageToken
     * @returns AccountListResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountList(organizationId, connectorId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/accounts",
        path: {
          "organization_id": organizationId
        },
        query: {
          "connector_id": connectorId,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Account
     * Directly connect a credential-managed native account for an org auth config.
     * @param organizationId
     * @param requestBody
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountCreate(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/accounts",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Account
     * Delete a connected account and revoke the connection
     * @param organizationId
     * @param accountId
     * @returns MessageResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountDelete(organizationId, accountId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/connectors/accounts/{account_id}",
        path: {
          "organization_id": organizationId,
          "account_id": accountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Account
     * Get a specific account by ID
     * @param organizationId
     * @param accountId
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountGet(organizationId, accountId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/accounts/{account_id}",
        path: {
          "organization_id": organizationId,
          "account_id": accountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Account
     * Replace a credential-managed account's credential, keeping the account and its id. Rotating by deleting and reconnecting issues a new id and strands every schedule, surface and grant that referenced the old one.
     * @param organizationId
     * @param accountId
     * @param requestBody
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountUpdate(organizationId, accountId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/organizations/{organization_id}/connectors/accounts/{account_id}",
        path: {
          "organization_id": organizationId,
          "account_id": accountId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Account Installations
     * Which GitHub App installations this account can reach, resolving and recording one when it is unambiguous.
     * @param organizationId
     * @param accountId
     * @param refresh Ask the provider again rather than trusting what is recorded. Editing an installation's repositories sends no callback and no reliable event, so this is how a change made on GitHub is seen.
     * @returns AccountInstallationsSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountInstallations(organizationId, accountId, refresh = false) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/accounts/{account_id}/github/installations",
        path: {
          "organization_id": organizationId,
          "account_id": accountId
        },
        query: {
          "refresh": refresh
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Bind Account Installation
     * Bind an account to one of the installations it can reach. An installation no organization holds yet needs GitHub's proof that the caller controls it: refused with `GITHUB_INSTALLATION_NOT_ADMINISTERED` (`details.reason`, `details.owner`) when GitHub says otherwise, and `GITHUB_INSTALLATION_MISSING_PERMISSION` (`details.permission`) when the installation has not granted the App `members: read`, so GitHub cannot say.
     * @param organizationId
     * @param accountId
     * @param requestBody
     * @returns AccountResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAccountBindInstallation(organizationId, accountId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/accounts/{account_id}/github/installations",
        path: {
          "organization_id": organizationId,
          "account_id": accountId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Auth Configs
     * @param organizationId
     * @param limit
     * @param pageToken
     * @returns AuthConfigListResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAuthConfigList(organizationId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/auth-configs",
        path: {
          "organization_id": organizationId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Auth Config
     * @param organizationId
     * @param requestBody
     * @returns AuthConfigResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAuthConfigCreate(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/auth-configs",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Auth Config
     * @param organizationId
     * @param authConfigName
     * @returns boolean Successful Response
     * @throws ApiError
     */
    static connectorAuthConfigDelete(organizationId, authConfigName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Auth Config
     * @param organizationId
     * @param authConfigName
     * @returns AuthConfigResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAuthConfigGet(organizationId, authConfigName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Auth Config
     * Update an install in place. Rotating an MCP server URL or an OAuth app no longer requires deleting the install, which cascades away every account connected to it. Accounts are never deleted here: if the change invalidates their credentials they are marked REAUTH_REQUIRED, and reconnecting updates them in place. `kind`, `connector_id` and `config_source` are immutable -- changing any of them reinterprets every stored operation and credential, so that is a new install rather than an update.
     * @param organizationId
     * @param authConfigName
     * @param requestBody
     * @returns AuthConfigUpdateResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAuthConfigUpdate(organizationId, authConfigName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Refresh Auth Config Operations
     * Re-discover the operations exposed by a discovery-based install (MCP server, OpenAPI URL). Use after the upstream server changes its tools, or to retry a discovery that failed when the install was created. Answers 200 whether or not the server responded -- the install is deliberately kept either way -- so read `status`: `failed` means the server refused and the retry is still outstanding.
     * @param organizationId
     * @param authConfigName
     * @returns AuthConfigOperationsRefreshResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorAuthConfigRefreshOperations(organizationId, authConfigName) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}/operations/refresh",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Initiate Connect Request
     * Initiate an OAuth connection request for a connector
     * @param organizationId
     * @param requestBody
     * @returns ConnectRequestResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorConnectRequestCreate(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/connect-requests",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Start Install Step
     * Start the installation leg for an account that is authorized but not yet installed, returning the URL to send the person to.
     * @param organizationId
     * @param requestBody
     * @returns InstallRequestResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorConnectRequestInstall(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/connect-requests/install",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Stop Using A GitHub Installation
     * This organization lets go of a GitHub App installation it holds. Other organizations holding the same installation keep theirs. Its accounts naming the installation forget it, and its schedules on it are switched off, with the reason. Only connecting through it again, or picking it on an account, takes it back, and that switches those schedules on again. Needs `org.installation.manage`.
     * @param organizationId
     * @param installationId
     * @returns MessageResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorGithubInstallationRelease(organizationId, installationId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/connectors/github/installations/{installation_id}",
        path: {
          "organization_id": organizationId,
          "installation_id": installationId
        },
        errors: {
          404: `That organization does not hold that installation`,
          422: `Validation Error`
        }
      });
    }
    /**
     * Organizations Using A GitHub Installation
     * Every Lemma organization holding this GitHub App installation, for an admin of it on GitHub: its GitHub user, or an admin of the GitHub organization it is installed on. GitHub is asked with `account_id`'s token; anyone else is refused.
     * @param organizationId
     * @param installationId
     * @param accountId A GitHub account of yours in this organization. GitHub is asked, with its token, whether you administer the installation.
     * @returns GithubInstallationHoldersSchema Successful Response
     * @throws ApiError
     */
    static connectorGithubInstallationHolders(organizationId, installationId, accountId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders",
        path: {
          "organization_id": organizationId,
          "installation_id": installationId
        },
        query: {
          "account_id": accountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * End An Organization's Use Of A GitHub Installation
     * An admin of this GitHub App installation on GitHub ends one Lemma organization's use of it, without uninstalling the App: that organization's accounts forget it and its schedules on it are switched off; every other organization keeps its own. GitHub is asked with `account_id`'s token. The organization can connect it again only on fresh proof.
     * @param organizationId
     * @param installationId
     * @param holderOrganizationId
     * @param accountId A GitHub account of yours in this organization. GitHub is asked, with its token, whether you administer the installation.
     * @returns MessageResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorGithubInstallationRevokeHolder(organizationId, installationId, holderOrganizationId, accountId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/connectors/github/installations/{installation_id}/holders/{holder_organization_id}",
        path: {
          "organization_id": organizationId,
          "installation_id": installationId,
          "holder_organization_id": holderOrganizationId
        },
        query: {
          "account_id": accountId
        },
        errors: {
          404: `That organization does not hold that installation`,
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Connector Status
     * @param organizationId
     * @returns ConnectorStatusResponse Successful Response
     * @throws ApiError
     */
    static connectorStatusGet(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/status",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Discover Connector Operations
     * @param organizationId
     * @param authConfigName
     * @param query
     * @param limit
     * @returns OperationDiscoverResponse Successful Response
     * @throws ApiError
     */
    static connectorOperationDiscover(organizationId, authConfigName, query, limit = 100) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/{auth_config_name}/operations",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        query: {
          "query": query,
          "limit": limit
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Connector Operation Details In Batch
     * @param organizationId
     * @param authConfigName
     * @param requestBody
     * @returns OperationDetailsBatchResponse Successful Response
     * @throws ApiError
     */
    static connectorOperationDetailsBatch(organizationId, authConfigName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/{auth_config_name}/operations/details",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Connector Operation Details
     * @param organizationId
     * @param authConfigName
     * @param operationName
     * @returns OperationDetail Successful Response
     * @throws ApiError
     */
    static connectorOperationDetail(organizationId, authConfigName, operationName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/{auth_config_name}/operations/{operation_name}",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName,
          "operation_name": operationName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * @deprecated
     * Execute Connector Operation (deprecated)
     * Deprecated: use `pod.connector.operation.execute`. Still served, through the connectors the caller's pod declares for this installation; a person outside any pod uses their own account.
     * @param organizationId
     * @param authConfigName
     * @param operationName
     * @param requestBody
     * @returns OperationExecutionResponse Successful Response
     * @throws ApiError
     */
    static connectorOperationExecute(organizationId, authConfigName, operationName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/connectors/{auth_config_name}/operations/{operation_name}/execute",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName,
          "operation_name": operationName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Connector Triggers
     * @param organizationId
     * @param authConfigName
     * @param search
     * @param limit
     * @returns AppTriggerListResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorTriggerList(organizationId, authConfigName, search, limit = 100) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/{auth_config_name}/triggers",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName
        },
        query: {
          "search": search,
          "limit": limit
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Connector Trigger
     * @param organizationId
     * @param authConfigName
     * @param triggerName
     * @returns AppTriggerResponseSchema Successful Response
     * @throws ApiError
     */
    static connectorTriggerGet(organizationId, authConfigName, triggerName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/connectors/{auth_config_name}/triggers/{trigger_name}",
        path: {
          "organization_id": organizationId,
          "auth_config_name": authConfigName,
          "trigger_name": triggerName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * What Removing An Installation Would Stop
     * Accounts, pod accounts and pod connectors on the installation, and the surfaces, schedules and MCP event subscriptions that run through them: organization-wide counts, and per pod for the pods the caller can open. If the second half cannot be read just now the first is still returned, with `complete: false`.
     * @param organizationId
     * @param authConfigId
     * @returns InstallationImpactResponse Successful Response
     * @throws ApiError
     */
    static connectorInstallationImpact(organizationId, authConfigId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/installations/{auth_config_id}/impact",
        path: {
          "organization_id": organizationId,
          "auth_config_id": authConfigId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * My Connections Here
     * One row per pod connector, judged for the caller: whose account a call by them runs as (`runs_as`), and what they can do about it (`me.standing`: ready, install, connect, use_existing, reconnect, waiting or not_allowed). `install` is GitHub's: the account in use reaches no GitHub App installation this organization holds, and `me.github` says why and who can fix it. `coverage` is filled for PER_MEMBER connectors when the caller may manage the pod's connectors; `github_bot` names the organization's GitHub App installations an APP connector can use. It declares no connector and adds no account. For a GitHub account the caller owns it asks GitHub where the account stands, as the account page does, and may bind the installation it reaches to the organization when GitHub says the caller administers it and they may install apps here. For anyone else's account it binds no new installation; it may record on the account one the organization already holds and the account's token reaches.
     * @param podId
     * @returns PodConnectionsResponse Successful Response
     * @throws ApiError
     */
    static podConnectionList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connections",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Accounts In Use In The Pod
     * @param podId
     * @returns PodAccountListResponse Successful Response
     * @throws ApiError
     */
    static podConnectorAccountList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connector-accounts",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Add One Of Your Accounts To The Pod
     * Use one of your organization accounts in this pod. The pod's per-member connector for its installation is reused or declared, and the account becomes your default here when you have none. A pod app's page may add one only as PERSONAL, for your own calls: sharing it is yours to do in Lemma.
     * @param podId
     * @param requestBody
     * @returns PodAccountResponse Successful Response
     * @throws ApiError
     */
    static podConnectorAccountAdd(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/connector-accounts",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Remove An Account From The Pod
     * @param podId
     * @param podAccountId
     * @returns void
     * @throws ApiError
     */
    static podConnectorAccountRemove(podId, podAccountId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/connector-accounts/{pod_account_id}",
        path: {
          "pod_id": podId,
          "pod_account_id": podAccountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Share Or Withdraw Your Account In The Pod
     * @param podId
     * @param podAccountId
     * @param requestBody
     * @returns PodAccountResponse Successful Response
     * @throws ApiError
     */
    static podConnectorAccountUpdate(podId, podAccountId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/connector-accounts/{pod_account_id}",
        path: {
          "pod_id": podId,
          "pod_account_id": podAccountId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Share Your Account As A Pod Connector
     * Owner only, and the caller must also manage the pod's connectors: share this pod account with the pod (if it is still yours alone) and run the SHARED connector `slug` as it -- pointing the existing one, switching the pod's PER_MEMBER or APP connector of that slug on the same installation to SHARED, or declaring it. Checked in full before anything changes, and done in one transaction: a refusal leaves the account and the connector as they were.
     * @param podId
     * @param podAccountId
     * @param requestBody
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    static podConnectorAccountShareAs(podId, podAccountId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/connector-accounts/{pod_account_id}/share-as",
        path: {
          "pod_id": podId,
          "pod_account_id": podAccountId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Pod Connectors
     * @param podId
     * @returns PodConnectorListResponse Successful Response
     * @throws ApiError
     */
    static podConnectorList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connectors",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Declare A Pod Connector
     * Declare a connector by an organization installation (`auth_config_id`) or by a catalog connector (`connector_id`): its organization default, or Lemma's own app for it installed now when the organization has none and the caller may install connectors. `slug` defaults to the installation's name; `mode` to PER_MEMBER. `mode: APP` (GitHub only, no shared account, POD visibility) acts as the organization's GitHub App, nobody's account: it needs only `pod.connector.manage`, from an app's page too, and its slug defaults to `github`, else `github-bot`.
     * @param podId
     * @param requestBody
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    static podConnectorCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/connectors",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Remove Pod Connector
     * @param podId
     * @param slug
     * @returns void
     * @throws ApiError
     */
    static podConnectorDelete(podId, slug) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/connectors/{slug}",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Connector
     * @param podId
     * @param slug
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    static podConnectorGet(podId, slug) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connectors/{slug}",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Pod Connector
     * @param podId
     * @param slug
     * @param requestBody
     * @returns PodConnectorResponse Successful Response
     * @throws ApiError
     */
    static podConnectorUpdate(podId, slug, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/connectors/{slug}",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Ask Members To Connect
     * Post one line, "This pod uses <connector> — connect yours: <connect_url>", in the own channel of each member a PER_MEMBER connector is waiting on (as `coverage` counts them). A member is asked about one connector at most once a day; those asked already are returned as `asked_recently`, and those whose line could not be posted, or whose last ask could not be checked, as `not_asked`.
     * @param podId
     * @param slug
     * @param requestBody
     * @returns AskMembersResponse Successful Response
     * @throws ApiError
     */
    static podConnectorAskMembers(podId, slug, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/connectors/{slug}/ask-members",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Who A Per-Member Connector Is Waiting On
     * For someone who may manage the pod's connectors: of the members who may use this PER_MEMBER connector, how many have connected a working account, and who has not. Viewers, and anyone a RESTRICTED connector leaves out, are not counted. Asked for one connector at a time, because it weighs each member's own access; listings leave it out.
     * @param podId
     * @param slug
     * @returns PodConnectorCoverage Successful Response
     * @throws ApiError
     */
    static podConnectorCoverage(podId, slug) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connectors/{slug}/coverage",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get An App Git Token For One Repository
     * For a connector that acts as the organization's GitHub App: an installation token on one repository, to read code or (with `write`) to push and open pull requests, lasting at most an hour. The installation is the one the organization holds on the repository's owner. A sandbox's git asks for it on every fetch and push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs as a person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, `APP_NOT_INSTALLED`, `GITHUB_APP_UNAVAILABLE`.
     * @param podId
     * @param slug
     * @param requestBody
     * @returns GitCredentialResponse Successful Response
     * @throws ApiError
     */
    static podConnectorGitCredentialCreate(podId, slug, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/connectors/{slug}/git-credential",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Discover Pod Connector Operations
     * @param podId
     * @param slug
     * @param query
     * @param limit
     * @returns OperationDiscoverResponse Successful Response
     * @throws ApiError
     */
    static podConnectorOperationList(podId, slug, query, limit = 100) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connectors/{slug}/operations",
        path: {
          "pod_id": podId,
          "slug": slug
        },
        query: {
          "query": query,
          "limit": limit
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Connector Operation
     * @param podId
     * @param slug
     * @param operationName
     * @returns OperationDetail Successful Response
     * @throws ApiError
     */
    static podConnectorOperationGet(podId, slug, operationName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/connectors/{slug}/operations/{operation_name}",
        path: {
          "pod_id": podId,
          "slug": slug,
          "operation_name": operationName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Execute Pod Connector Operation
     * Run an operation through a pod connector. The account it runs as is decided by the connector: the caller's own for a PER_MEMBER connector, the shared one for a SHARED connector, the organization's GitHub App for an APP connector (whatever `act_as` says; the installation is picked by the payload's `owner`, `org`, or the owner half of `repository`). Typed refusals: `CONNECTION_REQUIRED` and `REAUTH_REQUIRED` (with `connect_url`), `CONNECTOR_NEEDS_ACCOUNT`, `CONNECTOR_UNAVAILABLE`; with `act_as: app`, `APP_IDENTITY_FUNCTIONS_ONLY` and `APP_IDENTITY_UNAVAILABLE`; on APP, `APP_NOT_INSTALLED`, `APP_INSTALLATION_UNPROVEN` (installed on that owner, but an admin of it has to bind the installation), `APP_INSTALLATION_AMBIGUOUS` and `APP_IDENTITY_UNAVAILABLE` with `details.reason: user_only_operation`.
     * @param podId
     * @param slug
     * @param operationName
     * @param requestBody
     * @returns OperationExecutionResponse Successful Response
     * @throws ApiError
     */
    static podConnectorOperationExecute(podId, slug, operationName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/connectors/{slug}/operations/{operation_name}/execute",
        path: {
          "pod_id": podId,
          "slug": slug,
          "operation_name": operationName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/connectors.ts
  function encodePath(value) {
    return encodeURIComponent(value);
  }
  var ConnectorsNamespace = class {
    constructor(client, http, podId) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
      __publicField(this, "operations", {
        discover: (scope, options = {}) => this.client.request(() => {
          var _a2;
          return ConnectorsService.connectorOperationDiscover(
            scope.organizationId,
            scope.authConfigName,
            options.query,
            (_a2 = options.limit) != null ? _a2 : 100
          );
        }),
        list: async (scope, options = {}) => {
          var _a2;
          const response = await this.client.request(() => {
            var _a3;
            return ConnectorsService.connectorOperationDiscover(
              scope.organizationId,
              scope.authConfigName,
              options.query,
              (_a3 = options.limit) != null ? _a3 : 100
            );
          });
          return (_a2 = response.items) != null ? _a2 : [];
        },
        /**
         * Search operations across every installation in the organization, in one
         * request. Each hit carries the `auth_config` it belongs to, so a caller
         * that knows what it wants to do -- but not which connector provides it --
         * need not ask each installation in turn.
         */
        searchAll: (organizationId, options = {}) => this.client.request(() => {
          var _a2;
          return ConnectorsService.connectorOperationSearch(
            organizationId,
            options.query,
            (_a2 = options.limit) != null ? _a2 : 100
          );
        }),
        get: (scope, operationName) => this.client.request(() => ConnectorsService.connectorOperationDetail(
          scope.organizationId,
          scope.authConfigName,
          operationName
        )),
        details: (scope, operationNames) => {
          const body = { operation_names: operationNames };
          return this.client.request(() => ConnectorsService.connectorOperationDetailsBatch(
            scope.organizationId,
            scope.authConfigName,
            body
          ));
        },
        /**
         * @deprecated Use `connectors.pod.execute(slug, operationName, payload)`:
         * the pod connector decides the account, so drop `accountId`. Still served
         * -- through the connectors the pod declares for this installation -- and
         * each response says so, which this client logs once as a warning.
         */
        execute: (scope, operationName, payload, accountId) => {
          var _a2;
          const podId = (_a2 = scope.podId) != null ? _a2 : this.currentPodId();
          return this.http.request(
            "POST",
            `/organizations/${encodePath(scope.organizationId)}/connectors/${encodePath(scope.authConfigName)}/operations/${encodePath(operationName)}/execute`,
            {
              body: {
                payload,
                ...accountId ? { account_id: accountId } : {},
                ...podId ? { pod_id: podId } : {}
              }
            }
          );
        }
      });
      /**
       * The connectors this pod declares, addressed by slug. Running an operation
       * always goes through one: the pod connector decides whose account it runs
       * as (the caller's own, or the one the pod shares), so a call never names an
       * account. A missing or expired account comes back as a typed error carrying
       * `connect_url`, where the caller can fix it.
       */
      __publicField(this, "pod", {
        list: () => this.client.request(() => ConnectorsService.podConnectorList(this.podId())),
        /**
         * The pod's connections as they stand for the caller: one row per
         * connector, whose account it runs as, and what the caller can do next
         * (connect, use an account they have, reconnect, wait, or nothing). Also
         * whether the organization's GitHub App can serve as the pod's bot.
         */
        connections: () => this.client.request(() => ConnectorsService.podConnectionList(this.podId())),
        /**
         * The organization's GitHub App's token on one `owner/repo`, for git:
         * `read` reads code (`connector.read`), `write` can also push and open
         * pull requests (`connector.use`). Lasts an hour at most. Only for a
         * connector that acts as the App (`GIT_CREDENTIAL_APP_ONLY` otherwise).
         * The token is a secret: hand it to git and nothing else.
         */
        gitCredential: (slug, repository, options = {}) => this.client.request(() => {
          var _a2;
          return ConnectorsService.podConnectorGitCredentialCreate(
            this.podId(),
            slug,
            { repository, access: (_a2 = options.access) != null ? _a2 : "read" }
          );
        }),
        /**
         * One of the pod's connectors, by slug: its mode and status, and what the
         * caller may do with it -- `can_use` (run every operation) and `can_read`
         * (at least its read-only ones). Answers a run granted only the connector
         * (`connector.read` / `connector.use`), so it can look before it calls.
         * Not `connectors.get`, which reads the org-wide catalog.
         */
        get: (slug) => this.client.request(() => ConnectorsService.podConnectorGet(this.podId(), slug)),
        create: (payload) => this.client.request(() => ConnectorsService.podConnectorCreate(this.podId(), payload)),
        update: (slug, payload) => this.client.request(() => ConnectorsService.podConnectorUpdate(this.podId(), slug, payload)),
        delete: (slug) => this.client.request(() => ConnectorsService.podConnectorDelete(this.podId(), slug)),
        /**
         * Who of the members allowed to use a required per-member connector has
         * connected an account, and who it is still waiting on. Needs
         * `pod.connector.manage`.
         */
        coverage: (slug) => this.http.request(
          "GET",
          `/pods/${encodePath(this.podId())}/connectors/${encodePath(slug)}/coverage`
        ),
        /**
         * Ask the members a per-member connector is waiting on to connect: one
         * line each in their own channel with the pod. Each member is asked about
         * one connector at most once a day; `asked_recently` names the rest.
         * Needs `pod.connector.manage`. `userIds` asks only those of them.
         */
        askMembers: (slug, options = {}) => this.http.request(
          "POST",
          `/pods/${encodePath(this.podId())}/connectors/${encodePath(slug)}/ask-members`,
          { body: options.userIds ? { user_ids: options.userIds } : {} }
        ),
        operations: async (slug, options = {}) => {
          var _a2;
          const response = await this.client.request(() => {
            var _a3;
            return ConnectorsService.podConnectorOperationList(
              this.podId(),
              slug,
              options.query,
              (_a3 = options.limit) != null ? _a3 : 100
            );
          });
          return (_a2 = response.items) != null ? _a2 : [];
        },
        operation: (slug, operationName) => this.client.request(() => ConnectorsService.podConnectorOperationGet(
          this.podId(),
          slug,
          operationName
        )),
        execute: (slug, operationName, payload) => {
          const body = { payload };
          return this.client.request(() => ConnectorsService.podConnectorOperationExecute(
            this.podId(),
            slug,
            operationName,
            body
          ));
        },
        accounts: {
          list: () => this.client.request(() => ConnectorsService.podConnectorAccountList(this.podId())),
          add: (payload) => this.client.request(() => ConnectorsService.podConnectorAccountAdd(this.podId(), payload)),
          update: (podAccountId, payload) => this.client.request(() => ConnectorsService.podConnectorAccountUpdate(
            this.podId(),
            podAccountId,
            payload
          )),
          remove: (podAccountId) => this.client.request(() => ConnectorsService.podConnectorAccountRemove(this.podId(), podAccountId)),
          /**
           * Share one of your own pod accounts as the SHARED connector `slug`,
           * in one step: the connector is pointed at it or declared, and the
           * account shared with the pod, or neither happens.
           */
          shareAs: (podAccountId, slug, options = {}) => this.http.request(
            "POST",
            `/pods/${encodePath(this.podId())}/connector-accounts/${encodePath(podAccountId)}/share-as`,
            { body: { slug, ...options.purpose ? { purpose: options.purpose } : {} } }
          )
        }
      });
      __publicField(this, "triggers", {
        list: (scope, options = {}) => this.client.request(() => {
          var _a2;
          return ConnectorsService.connectorTriggerList(
            scope.organizationId,
            scope.authConfigName,
            options.search,
            (_a2 = options.limit) != null ? _a2 : 100
          );
        }),
        get: (scope, triggerName) => this.client.request(() => ConnectorsService.connectorTriggerGet(
          scope.organizationId,
          scope.authConfigName,
          triggerName
        ))
      });
      __publicField(this, "accounts", {
        list: (organizationId, options = {}) => this.client.request(() => {
          var _a2;
          return ConnectorsService.connectorAccountList(
            organizationId,
            options.connectorId,
            (_a2 = options.limit) != null ? _a2 : 100,
            options.pageToken
          );
        }),
        create: (organizationId, payload) => this.client.request(() => ConnectorsService.connectorAccountCreate(
          organizationId,
          payload
        )),
        get: (organizationId, accountId) => this.client.request(() => ConnectorsService.connectorAccountGet(
          organizationId,
          accountId
        )),
        delete: (organizationId, accountId) => this.client.request(() => ConnectorsService.connectorAccountDelete(
          organizationId,
          accountId
        )),
        /**
         * @deprecated Use list/get/create with an organization id. Kept only for
         * callers that still need the response shape while migrating.
         */
        listOrgScoped: (organizationId, options = {}) => {
          var _a2;
          return this.http.request(
            "GET",
            `/organizations/${encodePath(organizationId)}/connectors/accounts`,
            {
              params: {
                connector_id: options.connectorId,
                limit: (_a2 = options.limit) != null ? _a2 : 100,
                page_token: options.pageToken
              }
            }
          );
        }
      });
      __publicField(this, "authConfigs", {
        list: (organizationId, options = {}) => this.client.request(() => {
          var _a2;
          return ConnectorsService.connectorAuthConfigList(
            organizationId,
            (_a2 = options.limit) != null ? _a2 : 100,
            options.pageToken
          );
        }),
        create: (organizationId, payload) => this.client.request(() => ConnectorsService.connectorAuthConfigCreate(
          organizationId,
          payload
        )),
        get: (organizationId, authConfigName) => this.client.request(() => ConnectorsService.connectorAuthConfigGet(
          organizationId,
          authConfigName
        )),
        delete: (organizationId, authConfigName) => this.client.request(() => ConnectorsService.connectorAuthConfigDelete(
          organizationId,
          authConfigName
        )),
        // Updates an install in place. Rotating a server URL or an OAuth app this
        // way keeps the accounts attached to it; delete-and-recreate cascades them
        // away. Accounts whose credentials the change invalidates are marked for
        // reconnect, never deleted, and the response says how many.
        update: (organizationId, authConfigName, payload) => this.client.request(() => ConnectorsService.connectorAuthConfigUpdate(
          organizationId,
          authConfigName,
          payload
        )),
        // Re-discovers an MCP or OpenAPI install's operations. The recovery path:
        // deleting and recreating the install cascades away its accounts.
        refreshOperations: (organizationId, authConfigName) => this.client.request(() => ConnectorsService.connectorAuthConfigRefreshOperations(
          organizationId,
          authConfigName
        ))
      });
    }
    list(options = {}) {
      return this.client.request(() => {
        var _a2;
        return ConnectorsService.connectorList((_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
      });
    }
    get(connectorId) {
      return this.client.request(() => ConnectorsService.connectorGet(connectorId));
    }
    /** The client's pod when it has one; the deprecated execute works without. */
    currentPodId() {
      try {
        return this.podId();
      } catch {
        return void 0;
      }
    }
    /**
     * Every pod one of my accounts is in: its visibility there, the SHARED pod
     * connectors that run as it, and when it was last used.
     */
    accountPods(accountId) {
      return this.client.request(() => ConnectorsService.connectorAccountPods(accountId));
    }
    /**
     * What removing an installation would stop -- its accounts and every pod
     * connector declared on it, and what runs through those -- for the
     * confirmation shown before it goes. Installation managers only.
     */
    installationImpact(organizationId, authConfigId) {
      return this.client.request(() => ConnectorsService.connectorInstallationImpact(organizationId, authConfigId));
    }
    /**
     * Enable a connector for an organization, reusing an existing install only
     * when the caller has described nothing that would distinguish a new one.
     *
     * This used to return ANY active install with a matching connector id,
     * ignoring the submitted kind, config and name. The backend deliberately
     * permits many installs of one connector -- see the comment on the
     * `auth_configs` model, which says there is deliberately no
     * `(organization_id, connector_id)` uniqueness -- so this was the SDK
     * enforcing a constraint the schema had dropped, client-side and silently.
     *
     * Two things it broke. Every MCP server shares the catalog id `mcp`, every
     * database shares `sql`, every REST API shares `openapi`: a second one
     * returned the first, and the caller was told it worked. And choosing "use
     * my own credentials" for a connector the org already had returned the
     * Lemma-managed install, dropping the submitted client id and secret, so
     * OAuth then ran against Lemma's app rather than theirs.
     */
    async enableApp(organizationId, connectorId, options = {}) {
      var _a2, _b;
      const describesAParticularInstall = Boolean(
        options.name || options.config || options.config_source === "ORG_CUSTOM"
      );
      if (!describesAParticularInstall) {
        const configs = await this.authConfigs.list(organizationId, { limit: 100 });
        const candidates = configs.items.filter(
          (config) => config.connector_id === connectorId && config.status === "ACTIVE" && (!options.kind || config.kind === options.kind)
        );
        const existing = (_a2 = candidates.find((config) => config.is_default)) != null ? _a2 : candidates[0];
        if (existing) return existing;
      }
      return this.authConfigs.create(organizationId, {
        connector_id: connectorId,
        kind: options.kind,
        config_source: (_b = options.config_source) != null ? _b : "SYSTEM_DEFAULT",
        config: options.config,
        name: options.name
      });
    }
    /**
     * Replace a credential-managed account's credential, keeping its id.
     *
     * Deleting and reconnecting also rotates a credential, and issues a new
     * account id doing it — stranding every schedule, surface and grant pinned
     * to the old one, and leaving nothing behind at all if the reconnect fails.
     */
    rotateAccountCredentials(organizationId, accountId, credentials) {
      return this.client.request(() => ConnectorsService.connectorAccountUpdate(
        organizationId,
        accountId,
        { credentials }
      ));
    }
    createConnectRequest(organizationId, input) {
      const payload = typeof input === "string" ? { connector_id: input } : input;
      return this.client.request(() => ConnectorsService.connectorConnectRequestCreate(organizationId, payload));
    }
    /**
     * Where to send somebody who authorized but has not installed.
     *
     * A GitHub App's user token reaches only repositories the App is installed
     * on, so authorizing alone produces a working token that can read nothing.
     * The returned URL carries a single-use state that expires in thirty
     * minutes, so ask for it when the person is about to follow it.
     */
    createInstallRequest(organizationId, accountId, returnTo) {
      return this.client.request(() => ConnectorsService.connectorConnectRequestInstall(
        organizationId,
        { account_id: accountId, return_to: returnTo }
      ));
    }
    /**
     * Which GitHub App installations an account can reach.
     *
     * `refresh` asks the provider again rather than trusting what is recorded:
     * editing an installation's repositories sends no callback and no reliable
     * event, so this is how a change made on GitHub is seen.
     */
    accountInstallations(organizationId, accountId, refresh = false) {
      return this.client.request(() => ConnectorsService.connectorAccountInstallations(
        organizationId,
        accountId,
        refresh
      ));
    }
    /** Settle which installation an account speaks for, when it can reach several. */
    bindAccountInstallation(organizationId, accountId, installationId) {
      return this.client.request(() => ConnectorsService.connectorAccountBindInstallation(
        organizationId,
        accountId,
        { installation_id: installationId }
      ));
    }
    /**
     * Stop this organization using a GitHub App installation. Other
     * organizations holding the same installation keep theirs. Taking it back
     * is an explicit claim again. Needs `org.installation.manage`.
     */
    releaseGithubInstallation(organizationId, installationId) {
      return this.client.request(() => ConnectorsService.connectorGithubInstallationRelease(
        organizationId,
        installationId
      ));
    }
    /**
     * Every Lemma organization holding a GitHub App installation. For its
     * GitHub admin only: `accountId` is a GitHub account of yours, connected in
     * this organization, and GitHub is asked on every call whether it controls
     * the installation (`GITHUB_INSTALLATION_ADMIN_REQUIRED` otherwise).
     */
    githubInstallationHolders(organizationId, installationId, options) {
      return this.client.request(() => ConnectorsService.connectorGithubInstallationHolders(
        organizationId,
        installationId,
        options.accountId
      ));
    }
    /**
     * End one Lemma organization's hold on a GitHub App installation, as its
     * GitHub admin (proved as in `githubInstallationHolders`). Other
     * organizations keep theirs.
     */
    revokeGithubInstallationHolder(organizationId, installationId, holderOrganizationId, options) {
      return this.client.request(() => ConnectorsService.connectorGithubInstallationRevokeHolder(
        organizationId,
        installationId,
        holderOrganizationId,
        options.accountId
      ));
    }
  };

  // src/openapi_client/services/OrganizationsService.ts
  var OrganizationsService = class {
    /**
     * List My Organizations
     * Get all organizations the current user belongs to
     * @param limit
     * @param pageToken
     * @returns OrganizationListResponse Successful Response
     * @throws ApiError
     */
    static orgList(limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations",
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Organization
     * Create a new organization
     * @param requestBody
     * @returns OrganizationResponse Successful Response
     * @throws ApiError
     */
    static orgCreate(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List My Invitations
     * Get all pending invitations for the current user
     * @param status
     * @param limit
     * @param pageToken
     * @returns OrganizationInvitationListResponse Successful Response
     * @throws ApiError
     */
    static orgInvitationListMine(status = "PENDING" /* PENDING */, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/invitations",
        query: {
          "status": status,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Revoke Invitation
     * Revoke an organization invitation
     * @param invitationId
     * @returns void
     * @throws ApiError
     */
    static orgInvitationRevoke(invitationId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/invitations/{invitation_id}",
        path: {
          "invitation_id": invitationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Organization Invitation
     * Get an invitation by id
     * @param invitationId
     * @returns OrganizationInvitationResponse Successful Response
     * @throws ApiError
     */
    static orgInvitationGet(invitationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/invitations/{invitation_id}",
        path: {
          "invitation_id": invitationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Accept Invitation
     * Accept an organization invitation
     * @param invitationId
     * @returns OrganizationMessageResponse Successful Response
     * @throws ApiError
     */
    static orgInvitationAccept(invitationId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/invitations/{invitation_id}/accept",
        path: {
          "invitation_id": invitationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Organizations And Their Pods
     * Every organization the current user belongs to, each with the pods they can see in it. Replaces fetching the organization list and then one pod list per organization; the payload stays shallow so it does not grow with the contents of each pod.
     * @returns NavigationResponse Successful Response
     * @throws ApiError
     */
    static orgNavigation() {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/navigation"
      });
    }
    /**
     * Check Organization Slug Availability
     * Check whether an organization slug — the handle, and the only unique one of the two — is available. `name_available` is deprecated and always true: display names are labels, and two organizations may share one.
     * @param slug
     * @param name
     * @returns OrganizationSlugAvailabilityResponse Successful Response
     * @throws ApiError
     */
    static orgSlugAvailability(slug, name) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/slug-availability",
        query: {
          "slug": slug,
          "name": name
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Suggested Organizations
     * Get auto-join organizations matching the current user's email domain
     * @param limit
     * @param pageToken
     * @returns OrganizationListResponse Successful Response
     * @throws ApiError
     */
    static orgSuggested(limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/suggested",
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Organization
     * Get organization details
     * @param organizationId
     * @returns OrganizationResponse Successful Response
     * @throws ApiError
     */
    static orgGet(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Organization
     * Update an organization's name or join policy (owner only)
     * @param organizationId
     * @param requestBody
     * @returns OrganizationResponse Successful Response
     * @throws ApiError
     */
    static orgUpdate(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/organizations/{organization_id}",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Apps Across The Organization
     * Every app the current user may open in every pod they may open in the organization, most recently updated first. Each app is filtered by its own visibility against the user's permissions in its pod.
     * @param organizationId
     * @returns OrganizationAppListResponse Successful Response
     * @throws ApiError
     */
    static orgAppsList(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/apps",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Organization Home
     * One organization's landing page: every pod the current user can see, with its apps, its agents, and the user's roles in that pod. Replaces fetching apps and agents per pod. Cached briefly per user.
     * @param organizationId
     * @returns OrganizationHomeResponse Successful Response
     * @throws ApiError
     */
    static orgHome(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/home",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get When You Last Looked At Home
     * When the current user last marked the organization's Home seen, so it can say what moved since. Per user and per organization.
     * @param organizationId
     * @returns HomeSeenResponse Successful Response
     * @throws ApiError
     */
    static orgHomeSeenGet(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/home/seen",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Mark Home Seen
     * Mark the organization's Home seen by the current user, as of `seen_at` (now when omitted; a future moment is read as now). The mark only moves forward, so an older tab cannot undo a newer one. Returns the mark and what it was before.
     * @param organizationId
     * @param requestBody
     * @returns HomeSeenResponse Successful Response
     * @throws ApiError
     */
    static orgHomeSeenSet(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/organizations/{organization_id}/home/seen",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Organization Invitations
     * Get all pending invitations for an organization
     * @param organizationId
     * @param status
     * @param limit
     * @param pageToken
     * @returns OrganizationInvitationListResponse Successful Response
     * @throws ApiError
     */
    static orgInvitationList(organizationId, status = "PENDING" /* PENDING */, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/invitations",
        path: {
          "organization_id": organizationId
        },
        query: {
          "status": status,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Invite Member
     * Invite a user to join the organization
     * @param organizationId
     * @param requestBody
     * @returns OrganizationInvitationResponse Successful Response
     * @throws ApiError
     */
    static orgInvitationInvite(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/invitations",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Join Auto-Join Organization
     * Join an organization when the current user's email domain is allowed to auto-join
     * @param organizationId
     * @returns OrganizationResponse Successful Response
     * @throws ApiError
     */
    static orgJoinAutoJoin(organizationId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/organizations/{organization_id}/join",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Organization Members
     * Get all members of an organization
     * @param organizationId
     * @param limit
     * @param pageToken
     * @returns OrganizationMemberListResponse Successful Response
     * @throws ApiError
     */
    static orgMemberList(organizationId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/members",
        path: {
          "organization_id": organizationId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Remove Member
     * Remove a member from the organization
     * @param organizationId
     * @param memberId
     * @returns void
     * @throws ApiError
     */
    static orgMemberRemove(organizationId, memberId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/organizations/{organization_id}/members/{member_id}",
        path: {
          "organization_id": organizationId,
          "member_id": memberId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Member Role
     * Update a member's role in the organization
     * @param organizationId
     * @param memberId
     * @param requestBody
     * @returns OrganizationMemberResponse Successful Response
     * @throws ApiError
     */
    static orgMemberUpdateRole(organizationId, memberId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/organizations/{organization_id}/members/{member_id}/role",
        path: {
          "organization_id": organizationId,
          "member_id": memberId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List What Waits On You Across The Organization
     * Everything waiting on the current user in every pod they may open in the organization, as one list, oldest first: questions, approvals and Agent Host permission requests in their own conversations (one item per conversation); workflow forms and decisions assigned to them; and contacts waiting on a person, in pods where they hold `channel.read` and `contact.read`. Each item names its pod and what to open: a conversation, a workflow run or a channel.
     * @param organizationId
     * @param limit
     * @returns NeedsYouResponse Successful Response
     * @throws ApiError
     */
    static orgNeedsYouList(organizationId, limit = 100) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/needs-you",
        path: {
          "organization_id": organizationId
        },
        query: {
          "limit": limit
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * My Permissions In An Organization
     * The organization-level permission ids the caller holds here, such as `org.installation.manage`. Pod permissions are `/pods/{pod_id}/permissions/me`.
     * @param organizationId
     * @returns OrganizationEffectivePermissionsResponse Successful Response
     * @throws ApiError
     */
    static orgPermissionsMe(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/permissions/me",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get What Moved Lately In Each Pod
     * For every pod the current user may open in the organization, quiet ones included: their latest chats (conversations of no channel that they talk in, or that wait on them), the workflows and schedules that ran in the window -- one each, with the newest run and a count -- and a count per day of their conversations by the day each was last active, split into started by an agent (a schedule, a workflow, a notification, a task or another pod's ask) and by a person. Days are calendar days in `timezone`, the window ending today.
     * @param organizationId
     * @param days
     * @param chats Chats listed per pod.
     * @param timezone IANA time zone the days are counted in, e.g. Europe/Berlin.
     * @returns OrganizationRecentsResponse Successful Response
     * @throws ApiError
     */
    static orgRecentsGet(organizationId, days = 14, chats = 10, timezone = "UTC") {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/recents",
        path: {
          "organization_id": organizationId
        },
        query: {
          "days": days,
          "chats": chats,
          "timezone": timezone
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/organizations.ts
  var OrganizationsNamespace = class {
    constructor(client, http) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      /** When you last looked at an organization's Home, kept for you by the server. */
      __publicField(this, "homeSeen", {
        get: (orgId) => this.client.request(() => OrganizationsService.orgHomeSeenGet(orgId)),
        /**
         * Mark Home seen as of `seenAt` (an ISO time with its offset -- typically
         * when the page loaded), or now. The mark never moves back.
         */
        mark: (orgId, seenAt) => this.client.request(
          () => OrganizationsService.orgHomeSeenSet(orgId, seenAt ? { seen_at: seenAt } : null)
        )
      });
      __publicField(this, "members", {
        list: (orgId, options = {}) => this.client.request(
          () => {
            var _a2, _b;
            return OrganizationsService.orgMemberList(orgId, (_a2 = options.limit) != null ? _a2 : 100, (_b = options.pageToken) != null ? _b : options.cursor);
          }
        ),
        updateRole: (orgId, memberId, role) => this.client.request(
          () => OrganizationsService.orgMemberUpdateRole(orgId, memberId, { role })
        ),
        remove: (orgId, memberId) => this.client.request(() => OrganizationsService.orgMemberRemove(orgId, memberId))
      });
      __publicField(this, "invitations", {
        listMine: async (options = {}) => {
          var _a2, _b;
          if (options.status) {
            return this.client.request(
              () => {
                var _a3, _b2;
                return OrganizationsService.orgInvitationListMine(
                  options.status,
                  (_a3 = options.limit) != null ? _a3 : 100,
                  (_b2 = options.pageToken) != null ? _b2 : options.cursor
                );
              }
            );
          }
          return this.http.request("GET", "/organizations/invitations", {
            params: {
              limit: (_a2 = options.limit) != null ? _a2 : 100,
              page_token: (_b = options.pageToken) != null ? _b : options.cursor
            }
          });
        },
        list: async (orgId, options = {}) => {
          var _a2, _b;
          if (options.status) {
            return this.client.request(
              () => {
                var _a3, _b2;
                return OrganizationsService.orgInvitationList(
                  orgId,
                  options.status,
                  (_a3 = options.limit) != null ? _a3 : 100,
                  (_b2 = options.pageToken) != null ? _b2 : options.cursor
                );
              }
            );
          }
          return this.http.request(
            "GET",
            `/organizations/${encodeURIComponent(orgId)}/invitations`,
            {
              params: {
                limit: (_a2 = options.limit) != null ? _a2 : 100,
                page_token: (_b = options.pageToken) != null ? _b : options.cursor
              }
            }
          );
        },
        get: (invitationId) => this.client.request(() => OrganizationsService.orgInvitationGet(invitationId)),
        invite: (orgId, payload) => this.client.request(() => OrganizationsService.orgInvitationInvite(orgId, payload)),
        accept: (invitationId) => this.client.request(() => OrganizationsService.orgInvitationAccept(invitationId)),
        revoke: (invitationId) => this.client.request(() => OrganizationsService.orgInvitationRevoke(invitationId))
      });
    }
    list(options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return OrganizationsService.orgList((_a2 = options.limit) != null ? _a2 : 100, (_b = options.pageToken) != null ? _b : options.cursor);
        }
      );
    }
    get(orgId) {
      return this.client.request(() => OrganizationsService.orgGet(orgId));
    }
    /** Join an organization your email domain may join without an invitation. */
    join(orgId) {
      return this.client.request(() => OrganizationsService.orgJoinAutoJoin(orgId));
    }
    /**
     * Every organization you belong to, each with the pods you can see in it.
     *
     * One request instead of listing organizations and then a pod list per
     * organization. Names and ids only — use {@link home} for one organization's
     * apps, agents and roles.
     */
    navigation() {
      return this.client.request(() => OrganizationsService.orgNavigation());
    }
    /**
     * The organization-level permission ids you hold in it, such as
     * `org.installation.manage`. Ask for a permission, not a role: the server
     * decides who holds what.
     */
    permissionsMe(orgId) {
      return this.http.request(
        "GET",
        `/organizations/${encodeURIComponent(orgId)}/permissions/me`
      );
    }
    /** One organization's pods, with their apps, agents and your roles. */
    home(orgId) {
      return this.client.request(() => OrganizationsService.orgHome(orgId));
    }
    /**
     * Everything waiting on you in every pod you may open in one organization,
     * oldest first: questions, approvals and permission requests in your
     * conversations, workflow forms and decisions assigned to you, and contacts
     * waiting on a person where you look after contacts. One request instead of
     * one per pod per kind.
     */
    needsYou(orgId, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return OrganizationsService.orgNeedsYouList(orgId, (_a2 = options.limit) != null ? _a2 : 100);
        }
      );
    }
    /**
     * What moved lately in each pod you may open in one organization: your
     * latest chats, the workflows and schedules that ran, and your conversations
     * per day, split by whether an agent or a person started them. Pass your
     * IANA `timezone` so the days are your days.
     */
    recents(orgId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b, _c;
          return OrganizationsService.orgRecentsGet(
            orgId,
            (_a2 = options.days) != null ? _a2 : 14,
            (_b = options.chats) != null ? _b : 10,
            (_c = options.timezone) != null ? _c : "UTC"
          );
        }
      );
    }
    /** Every app you may open across one organization's pods, newest first. */
    apps(orgId) {
      return this.client.request(() => OrganizationsService.orgAppsList(orgId));
    }
    create(payload) {
      return this.client.request(() => OrganizationsService.orgCreate(payload));
    }
  };

  // src/openapi_client/services/PodMembersService.ts
  var PodMembersService = class {
    /**
     * Hand A Person's Work To Another Member
     * Put another member's name on what one person has been responsible for.
     *
     * Their agents, apps, functions and workflows move at once. Their tables, the
     * rows that are theirs on tables whose every row you may change, their team
     * automations and the customers they look after follow in the background.
     * Team automations arrive paused: they run as a person, so the new one turns
     * each on. Private files, conversations, connected accounts and personal
     * automations stay where they are.
     * @param podId
     * @param requestBody
     * @returns HandoverResponse Successful Response
     * @throws ApiError
     */
    static podMemberHandOver(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/handover",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * See What A Person Owns In A Pod
     * What this person owns here, by kind, before handing it to somebody.
     *
     * Works for somebody who has left the pod.
     * @param podId
     * @param userId
     * @returns MemberWorkResponse Successful Response
     * @throws ApiError
     */
    static podMemberWork(podId, userId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/handover/{user_id}",
        path: {
          "pod_id": podId,
          "user_id": userId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Pod Members
     * List all members of a pod
     * @param podId
     * @param limit
     * @param pageToken
     * @returns PodMemberListResponse Successful Response
     * @throws ApiError
     */
    static podMemberList(podId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/members",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Add Pod Member
     * Add a member to a pod
     * @param podId
     * @param requestBody
     * @returns PodMemberResponse Successful Response
     * @throws ApiError
     */
    static podMemberAdd(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/members",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Lookup Pod Member By Email
     * Resolve a pod member by email
     * @param podId
     * @param email
     * @returns PodMemberDetailResponse Successful Response
     * @throws ApiError
     */
    static podMemberLookupByEmail(podId, email) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/members/lookup/by-email",
        path: {
          "pod_id": podId
        },
        query: {
          "email": email
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Lookup Pod Member By User ID
     * Resolve a pod member by user id
     * @param podId
     * @param userId
     * @returns PodMemberDetailResponse Successful Response
     * @throws ApiError
     */
    static podMemberLookupByUserId(podId, userId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/members/lookup/by-user-id/{user_id}",
        path: {
          "pod_id": podId,
          "user_id": userId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Remove Pod Member
     * Remove a member from a pod
     * @param podId
     * @param podMemberId
     * @returns void
     * @throws ApiError
     */
    static podMemberRemove(podId, podMemberId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/members/{pod_member_id}",
        path: {
          "pod_id": podId,
          "pod_member_id": podMemberId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Member
     * Get a pod member by pod member id
     * @param podId
     * @param podMemberId
     * @returns PodMemberDetailResponse Successful Response
     * @throws ApiError
     */
    static podMemberGet(podId, podMemberId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/members/{pod_member_id}",
        path: {
          "pod_id": podId,
          "pod_member_id": podMemberId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Member Roles
     * Update a pod member's roles
     * @param podId
     * @param podMemberId
     * @param requestBody
     * @returns PodMemberResponse Successful Response
     * @throws ApiError
     */
    static podMemberUpdateRoles(podId, podMemberId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/members/{pod_member_id}/roles",
        path: {
          "pod_id": podId,
          "pod_member_id": podMemberId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pod-members.ts
  var PodMembersNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    list(podId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return PodMembersService.podMemberList(podId, (_a2 = options.limit) != null ? _a2 : 100, (_b = options.pageToken) != null ? _b : options.cursor);
        }
      );
    }
    add(podId, payload) {
      return this.client.request(() => PodMembersService.podMemberAdd(podId, payload));
    }
    get(podId, podMemberId) {
      return this.client.request(() => PodMembersService.podMemberGet(podId, podMemberId));
    }
    lookupByEmail(podId, email) {
      return this.client.request(() => PodMembersService.podMemberLookupByEmail(podId, email));
    }
    lookupByUserId(podId, userId) {
      return this.client.request(() => PodMembersService.podMemberLookupByUserId(podId, userId));
    }
    updateRole(podId, podMemberId, role) {
      return this.client.request(
        () => PodMembersService.podMemberUpdateRoles(podId, podMemberId, { roles: [role] })
      );
    }
    updateRoles(podId, podMemberId, roles) {
      return this.client.request(
        () => PodMembersService.podMemberUpdateRoles(podId, podMemberId, { roles })
      );
    }
    remove(podId, podMemberId) {
      return this.client.request(() => PodMembersService.podMemberRemove(podId, podMemberId));
    }
    /** What a person owns in the pod, by kind, and which of it you may hand
     *  over. Works for someone who has left. */
    work(podId, userId) {
      return this.client.request(() => PodMembersService.podMemberWork(podId, userId));
    }
    /** Make another member responsible for what one person owned.
     *  `include_personal` is refused while that person is still in the pod. */
    handOver(podId, payload) {
      return this.client.request(() => PodMembersService.podMemberHandOver(podId, payload));
    }
  };

  // src/openapi_client/services/PodPermissionsService.ts
  var PodPermissionsService = class {
    /**
     * Get Pod Permission Catalog
     * @param podId
     * @returns PodPermissionCatalogResponse Successful Response
     * @throws ApiError
     */
    static podPermissionsCatalog(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/permissions/catalog",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get My Pod Permissions
     * @param podId
     * @returns PodEffectivePermissionsResponse Successful Response
     * @throws ApiError
     */
    static podPermissionsMe(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/permissions/me",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pod-permissions.ts
  var PodPermissionsNamespace = class {
    constructor(client, http, podId) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
    }
    catalog(podId) {
      return this.client.request(() => PodPermissionsService.podPermissionsCatalog(podId != null ? podId : this.podId()));
    }
    me(podId) {
      const targetPodId = encodeURIComponent(podId != null ? podId : this.podId());
      return this.http.request("GET", `/pods/${targetPodId}/permissions/me`);
    }
  };

  // src/openapi_client/services/PodJoinRequestsService.ts
  var PodJoinRequestsService = class {
    /**
     * List Pod Join Requests
     * List join requests for a pod
     * @param podId
     * @param statusFilter
     * @param limit
     * @param pageToken
     * @returns PodJoinRequestListResponse Successful Response
     * @throws ApiError
     */
    static podJoinRequestList(podId, statusFilter, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/join-requests",
        path: {
          "pod_id": podId
        },
        query: {
          "status_filter": statusFilter,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Pod Join Request
     * Create a join request for the current user to access this pod
     * @param podId
     * @returns PodJoinRequestCreateResponse Successful Response
     * @throws ApiError
     */
    static podJoinRequestCreate(podId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/join-requests",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Withdraw My Pod Join Request
     * Take back the current user's pending join request for this pod
     * @param podId
     * @returns PodJoinRequestCreateResponse Successful Response
     * @throws ApiError
     */
    static podJoinRequestWithdraw(podId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/join-requests/me",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get My Pod Join Request
     * Get the current user's pending join request for this pod, or the last one if it was rejected
     * @param podId
     * @returns any Successful Response
     * @throws ApiError
     */
    static podJoinRequestMe(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/join-requests/me",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Approve Pod Join Request
     * Approve a pending pod join request and add user to org/pod
     * @param podId
     * @param joinRequestId
     * @param requestBody
     * @returns PodJoinRequestCreateResponse Successful Response
     * @throws ApiError
     */
    static podJoinRequestApprove(podId, joinRequestId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/join-requests/{join_request_id}/approve",
        path: {
          "pod_id": podId,
          "join_request_id": joinRequestId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Reject Pod Join Request
     * Turn down a pending pod join request; the asker is told by email
     * @param podId
     * @param joinRequestId
     * @returns PodJoinRequestCreateResponse Successful Response
     * @throws ApiError
     */
    static podJoinRequestReject(podId, joinRequestId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/join-requests/{join_request_id}/reject",
        path: {
          "pod_id": podId,
          "join_request_id": joinRequestId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pod-join-requests.ts
  var PodJoinRequestsNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    create(podId) {
      return this.client.request(() => PodJoinRequestsService.podJoinRequestCreate(podId));
    }
    me(podId) {
      return this.client.request(() => PodJoinRequestsService.podJoinRequestMe(podId));
    }
    /** Take back your own pending request, before anybody answers it. */
    withdraw(podId) {
      return this.client.request(() => PodJoinRequestsService.podJoinRequestWithdraw(podId));
    }
    list(podId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return PodJoinRequestsService.podJoinRequestList(
            podId,
            options.status,
            (_a2 = options.limit) != null ? _a2 : 100,
            (_b = options.pageToken) != null ? _b : options.cursor
          );
        }
      );
    }
    approve(podId, joinRequestId, payload = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return PodJoinRequestsService.podJoinRequestApprove(podId, joinRequestId, {
            org_role: (_a2 = payload.org_role) != null ? _a2 : "ORG_MEMBER" /* ORG_MEMBER */,
            pod_role: (_b = payload.pod_role) != null ? _b : "POD_USER" /* POD_USER */
          });
        }
      );
    }
    /** Turn a pending request down; the asker is told by email. */
    reject(podId, joinRequestId) {
      return this.client.request(
        () => PodJoinRequestsService.podJoinRequestReject(podId, joinRequestId)
      );
    }
  };

  // src/openapi_client/services/PodBundleService.ts
  var PodBundleService = class {
    /**
     * Download A Bundle Archive
     * Stream a bundle archive (application/zip) by signed token. Requires an authenticated lemma user AND a valid token; not pod-scoped, so a share link works for any signed-in user. 410 if the token is invalid/expired or the archive was swept.
     * @param token Signed download token.
     * @returns any Successful Response
     * @throws ApiError
     */
    static podBundleDownload(token) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/bundle/download",
        query: {
          "token": token
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Templates to start a Lemma from
     * The templates that ship with this server, one card each: what a Lemma made from it owns and how that is counted, its face, where its work happens, what it brings and the first lines of its plan. Start one with POST /pods/start.
     * @returns OutcomeTemplateCard Successful Response
     * @throws ApiError
     */
    static podBundleTemplates() {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/bundle/templates"
      });
    }
    /**
     * Start a Lemma
     * Make a pod that owns something, in one transaction: the pod, what it owns, a template's own rules in its shared memory, and the chat where its agent sets itself up, opened with the caller's first message. From a template (`template`, with `due` for a finish line) it also brings the template's tables, skill and schedules, applied by a worker, and its agent starts once they are in; from the caller's own words (`outcome` and `name`) its agent starts at once. A failure leaves nothing behind. 404 for a template that is not here; 403 outside the organization; 409 when its name collides with one made at the same moment.
     * @param requestBody
     * @returns StartLemmaResponse Successful Response
     * @throws ApiError
     */
    static podStart(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/start",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Start Pod Export
     * Enqueue a pod export. Returns 202 with an export_id; poll the status endpoint until READY, then fetch the signed download_url.
     * @param podId
     * @param requestBody
     * @returns ExportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleExportStart(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/exports",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Export Status
     * Poll the status of a pod export (Redis-only; 410 when expired). When READY, includes the signed download_url, its expires_at, and any data-cap warnings.
     * @param podId
     * @param exportId
     * @returns ExportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleExportGet(podId, exportId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/exports/{export_id}",
        path: {
          "pod_id": podId,
          "export_id": exportId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Start Pod Import
     * Import a pod bundle from a URL. kind=URL takes a lemma signed download URL (from an export, or from POST …/bundle/uploads); kind=GITHUB takes a repo (repo_url or owner+repo), fetched through the pod's `github` connector as the importer, or anonymously for a public repo, and an optional `path` to a folder inside it that holds the bundle; kind=TEMPLATE takes the name of a template that ships with Lemma (404 when there is none by that name). Returns 202 with an import_id; poll status until AWAITING_CONFIRMATION, review the plan, then apply.
     * @param podId
     * @param requestBody
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleImportStart(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/imports",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Cancel Pod Import
     * Abort a running import and delete its state + staged archive.
     * @param podId
     * @param importId
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleImportCancel(podId, importId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/bundle/imports/{import_id}",
        path: {
          "pod_id": podId,
          "import_id": importId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Import Status
     * Poll the status + plan of a pod import (Redis-only; 410 when expired).
     * @param podId
     * @param importId
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleImportGet(podId, importId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/imports/{import_id}",
        path: {
          "pod_id": podId,
          "import_id": importId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Apply Pod Import
     * Apply a planned import. Requires confirm_destructive when the plan drops or alters columns, and resolved values for any required variables. Returns 202; poll the status endpoint for per-step progress.
     * @param podId
     * @param importId
     * @param requestBody
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleImportApply(podId, importId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/imports/{import_id}/apply",
        path: {
          "pod_id": podId,
          "import_id": importId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Stream Pod Import Progress
     * Server-Sent Events for an import. The first frame is a full state snapshot; subsequent frames are live status/step/progress updates. The stream closes when the import reaches a terminal state or expires.
     * @param podId
     * @param importId
     * @returns any Successful Response
     * @throws ApiError
     */
    static podBundleImportEvents(podId, importId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/imports/{import_id}/events",
        path: {
          "pod_id": podId,
          "import_id": importId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Re-plan Pod Import
     * Re-run planning against the still-staged bundle (410 if swept).
     * @param podId
     * @param importId
     * @returns ImportStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundleImportReplan(podId, importId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/imports/{import_id}/replan",
        path: {
          "pod_id": podId,
          "import_id": importId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Installed Bundles
     * The bundles installed in this pod, each with how many parts it brought.
     * @param podId
     * @returns InstalledBundleListResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstalledList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/installed",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Installed Bundle
     * One installed bundle and every part it brought: created by it, or adopted because the pod already had it, with each part's fingerprint when it was recorded, whether the pod still has it, and whether it was edited since (its fingerprint now differs).
     * @param podId
     * @param bundleKey
     * @returns InstalledBundleResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstalledGet(podId, bundleKey) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/installed/{bundle_key}",
        path: {
          "pod_id": podId,
          "bundle_key": bundleKey
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Claim Installed Bundle Parts
     * Record parts as made by this bundle (origin=created), fingerprinted now, whatever they were recorded as. The repair for a part an import kept as the pod's own when it was the bundle's -- one a failed import made, found already there by the next import of the bundle. Once claimed, an upgrade rewrites the part and sets its access, and an uninstall removes it. Name the parts, or set all_adopted to claim every part the install records as adopted. 400 names any part the pod lacks; 409 any another installed bundle made; all_adopted on a bundle not installed is 404. Writes nothing when it refuses.
     * @param podId
     * @param bundleKey
     * @param requestBody
     * @returns InstalledBundleResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstalledPartsClaim(podId, bundleKey, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/installed/{bundle_key}/claim",
        path: {
          "pod_id": podId,
          "bundle_key": bundleKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Record Installed Bundle Parts
     * Record parts a bundle brought into this pod, for an import done outside the server's import job. Idempotent and additive: a part already recorded is never removed. origin=created (the import made or wrote the part) records it with its fingerprint now; origin=adopted records it only when it is not recorded yet. The server resolves each part by name and fingerprints it; 400 names any part the pod lacks. `forget` drops the records of parts no longer the bundle's (removed or detached by an upgrade); only forgetting on a bundle not installed is 404.
     * @param podId
     * @param bundleKey
     * @param requestBody
     * @returns InstalledBundleResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstalledPartsRecord(podId, bundleKey, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/bundle/installed/{bundle_key}/parts",
        path: {
          "pod_id": podId,
          "bundle_key": bundleKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Uninstall Bundle
     * Remove what this bundle made and nobody has changed since: workflows, agents, functions, and tables (with drop_data; otherwise a table is kept with its rows and detached). Kept, with the reason: parts the pod already had, parts changed since, parts another installed bundle also holds, and schedules, apps and surfaces. dry_run=true only plans. Stops at the first failure; asking again continues.
     * @param podId
     * @param bundleKey
     * @param requestBody
     * @returns UninstallBundleResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstalledUninstall(podId, bundleKey, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/installed/{bundle_key}/uninstall",
        path: {
          "pod_id": podId,
          "bundle_key": bundleKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Install Plugins
     * Install several plugins -- bundles in folders of GitHub repositories -- into this pod, in the order named. Returns 202 with an install_id at once; the server fetches, plans and applies each with its install page's defaults, and keeps going when nobody polls. A plugin whose page would ask a question stops before anything is applied (NEEDS_ANSWER) and the next one goes ahead. Each plugin counts as one import against the daily import limit.
     * @param podId
     * @param requestBody
     * @returns PluginInstallResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstallStart(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/installs",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Plugin Install Status
     * Where each plugin of an install is: its state, steps done of its plan, the step running, and why it stopped. Only its starter's: anyone else gets 404.
     * @param podId
     * @param installId
     * @returns PluginInstallResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstallGet(podId, installId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/installs/{install_id}",
        path: {
          "pod_id": podId,
          "install_id": installId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Retry Failed Plugins
     * Put every FAILED plugin of the install back in the queue. One with a plan carries on from the step that failed; the steps already applied stay. One that failed before its plan was made starts over. The others are left as they are.
     * @param podId
     * @param installId
     * @returns PluginInstallResponse Successful Response
     * @throws ApiError
     */
    static podBundleInstallRetry(podId, installId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/installs/{install_id}/retry",
        path: {
          "pod_id": podId,
          "install_id": installId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Publish Pod To GitHub
     * Publish the pod as a bundle to a GitHub repository, as the account the pod's `github` connector resolves to for the caller. Refused up front with `CONNECTION_REQUIRED` / `REAUTH_REQUIRED` (with `connect_url`) or `POD_CONNECTOR_NOT_FOUND` when there is none. Returns 202 with a publish_id; poll the status endpoint for the repo URL.
     * @param podId
     * @param requestBody
     * @returns PublishStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundlePublishStart(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/publishes",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Publish Status
     * Poll the status of a pod publish (Redis-only; 410 when expired).
     * @param podId
     * @param publishId
     * @returns PublishStatusResponse Successful Response
     * @throws ApiError
     */
    static podBundlePublishGet(podId, publishId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/publishes/{publish_id}",
        path: {
          "pod_id": podId,
          "publish_id": publishId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Stream Pod Publish Progress
     * Server-Sent Events for a publish (snapshot then live frames).
     * @param podId
     * @param publishId
     * @returns any Successful Response
     * @throws ApiError
     */
    static podBundlePublishEvents(podId, publishId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/bundle/publishes/{publish_id}/events",
        path: {
          "pod_id": podId,
          "publish_id": publishId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Stage A Local Bundle Upload
     * Upload a local .zip bundle and receive a signed lemma download URL to pass to POST …/bundle/imports as kind=URL. The only multipart endpoint; it stages bytes and mints a URL, nothing more.
     * @param podId
     * @param formData
     * @returns UploadResponse Successful Response
     * @throws ApiError
     */
    static podBundleUpload(podId, formData) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/bundle/uploads",
        path: {
          "pod_id": podId
        },
        formData,
        mediaType: "multipart/form-data",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/openapi_client/services/PodsService.ts
  var PodsService = class {
    /**
     * List Pods by Organization
     * List all pods in an organization
     * @param organizationId
     * @param limit
     * @param pageToken
     * @returns PodListResponse Successful Response
     * @throws ApiError
     */
    static podList(organizationId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/pods",
        path: {
          "organization_id": organizationId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Pods the Caller Can Join
     * The organization's pods the caller is not in and may join without asking: those open to the organization (ORG_MEMBERS) or to everyone (PUBLIC). Join one with `POST /pods/{pod_id}/join`. Empty for an organization owner, who already opens every pod. 403 for someone outside the organization.
     * @param organizationId
     * @param limit
     * @param pageToken
     * @returns JoinablePodListResponse Successful Response
     * @throws ApiError
     */
    static podListJoinable(organizationId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/organizations/{organization_id}/pods/joinable",
        path: {
          "organization_id": organizationId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Pod
     * Create a new pod
     * @param requestBody
     * @returns PodResponse Successful Response
     * @throws ApiError
     */
    static podCreate(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Find a Pod by Name
     * Which pod a web address spelled in names means (`/l/{organization}/{pod}/...`): `organization` is the organization's handle, `pod` the pod's name as one word of an address -- lower case, letters and digits, a hyphen for every other run. Answers only for a pod the caller could already see by name or walk into without asking: one they are in, any pod for the organization's owner, a pod open to everyone, and a pod open to the organization for anyone in it or free to join it. Every other name, an unknown handle, and a word two pods share are one 404. Open the pod, or ask to join it, by the id.
     * @param organization
     * @param pod
     * @returns NamedPodResponse Successful Response
     * @throws ApiError
     */
    static podFindByName(organization, pod) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/by-name",
        query: {
          "organization": organization,
          "pod": pod
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Pod
     * Delete a pod
     * @param podId
     * @returns void
     * @throws ApiError
     */
    static podDelete(podId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod
     * Get pod details
     * @param podId
     * @returns PodResponse Successful Response
     * @throws ApiError
     */
    static podGet(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Pod
     * Update pod details; only the fields sent change
     * @param podId
     * @param requestBody
     * @returns PodResponse Successful Response
     * @throws ApiError
     */
    static podUpdate(podId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Join Pod
     * Self-join a pod when its join policy (ORG_MEMBERS / PUBLIC) allows it
     * @param podId
     * @returns PodMemberResponse Successful Response
     * @throws ApiError
     */
    static podJoin(podId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/join",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Clear what the pod owns
     * Let the pod's outcome go. Nothing else about the pod changes, and the weeks its measure was read in are kept: setting the same measure again brings back every week no other measure has been read in since.
     * @param podId
     * @returns void
     * @throws ApiError
     */
    static outcomeClear(podId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/outcome",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Set what the pod owns
     * Set what the pod owns, replacing what it had: a bar held every week (kind=week) or a finish line by a date (kind=date), with the target and unit it is held to and the measure that counts it. A measure is one read-only SQL query over the pod's tables that answers a single number, read for every member alike; a new or changed one is read once before it is kept, and refused when the caller cannot read every row it counts (403), names a table that is not there (404), or does not answer one number (422).
     * @param podId
     * @param requestBody
     * @returns OutcomeSetResponse Successful Response
     * @throws ApiError
     */
    static outcomeSet(podId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/outcome",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/openapi_client/services/QueryService.ts
  var QueryService = class {
    /**
     * Execute Query
     * Execute a read-only SQL query inside the datastore schema. Joins, aggregates, subqueries, and cross-table reads are allowed, including across RLS-enabled tables — rows of RLS tables are scoped to the caller by default (pod admins included). Pass `mode=admin` to read every member's rows, which requires permission to administer each referenced RLS table. Only a single read-only statement is permitted; mutating statements and cross-schema references are rejected. Results are capped at the deployment's row limit: `total` is how many rows came back, and `truncated` says whether more matched.
     * @param podId
     * @param requestBody
     * @param mode Row-visibility mode for RLS-enabled tables referenced by the query. Omitted/`USER` (default) scopes their rows to the signed-in user — the per-user data apps and functions expect. `ADMIN` returns every member's rows and requires permission to administer every RLS table the query touches; a caller without it gets a 403. Non-RLS tables are unaffected.
     * @returns DatastoreQueryResponse Successful Response
     * @throws ApiError
     */
    static queryExecute(podId, requestBody, mode) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/query",
        path: {
          "pod_id": podId
        },
        query: {
          "mode": mode
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Where the pod has stood, week by week
     * The last `weeks` weeks of the pod's measure, each on its last reading. The measure is read on a schedule and when it is set; a week it was never read in has a null value.
     * @param podId
     * @param weeks
     * @returns OutcomeHistoryResponse Successful Response
     * @throws ApiError
     */
    static outcomeHistory(podId, weeks = 8) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/outcome/history",
        path: {
          "pod_id": podId
        },
        query: {
          "weeks": weeks
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Where the pod stands
     * What the pod owns and what its measure answers now. The measure is read over every row of the tables it names, so every member sees the same number, including members who cannot open some of those rows; only someone who can read all of them may set it. A measure that cannot be read comes back as a `problem` rather than an error.
     * @param podId
     * @returns OutcomeStandingResponse Successful Response
     * @throws ApiError
     */
    static outcomeStanding(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/outcome/standing",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pods.ts
  var PodsNamespace = class {
    constructor(client, http) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      /**
       * The bundles installed in a pod, by key (the bundle's `pod.json` name as a
       * slug), and the parts each brought: `created` by it or `adopted` because the
       * pod already had them.
       */
      __publicField(this, "bundleInstalls", {
        list: (podId) => this.client.request(() => PodBundleService.podBundleInstalledList(podId)),
        /** Each part says whether the pod still has it and was `edited` since. */
        get: (podId, bundleKey) => this.client.request(() => PodBundleService.podBundleInstalledGet(podId, bundleKey)),
        /**
         * Record parts a client-side import brought (additive, idempotent), and
         * `forget` the ones an upgrade removed or detached.
         */
        recordParts: (podId, bundleKey, payload) => this.client.request(
          () => PodBundleService.podBundleInstalledPartsRecord(podId, bundleKey, payload)
        ),
        /**
         * Remove what the bundle made and nobody has changed since; `dry_run`
         * only plans, and a table goes only with `drop_data`.
         */
        uninstall: (podId, bundleKey, payload = {}) => this.client.request(
          () => PodBundleService.podBundleInstalledUninstall(podId, bundleKey, payload)
        )
      });
      /** What a pod owns, and where it stands against it. */
      __publicField(this, "outcome", {
        /** The number now, read the same for every member. */
        standing: (podId) => this.client.request(() => QueryService.outcomeStanding(podId)),
        /** The last `weeks` weeks, each on its last reading; null where unread. */
        history: (podId, weeks = 8) => this.client.request(() => QueryService.outcomeHistory(podId, weeks)),
        /** Set what the pod owns. A new or changed measure is read once first. */
        set: (podId, payload) => this.client.request(() => PodsService.outcomeSet(podId, payload)),
        /** Let what the pod owns go. */
        clear: (podId) => this.client.request(() => PodsService.outcomeClear(podId))
      });
    }
    list(options = {}) {
      var _a2;
      if (options.organizationId) {
        return this.listByOrganization(options.organizationId, {
          limit: options.limit,
          pageToken: (_a2 = options.pageToken) != null ? _a2 : options.cursor
        });
      }
      throw new Error("organizationId is required for pods.list(). Use listByOrganization(organizationId).");
    }
    listByOrganization(organizationId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return PodsService.podList(organizationId, (_a2 = options.limit) != null ? _a2 : 100, (_b = options.pageToken) != null ? _b : options.cursor);
        }
      );
    }
    /**
     * The organization's pods you are not in and may join without asking: those
     * open to the organization (`ORG_MEMBERS`) or to everyone (`PUBLIC`). Join
     * one with `join(podId)`. Empty for an organization owner, who already opens
     * every pod.
     */
    listJoinable(organizationId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return PodsService.podListJoinable(organizationId, (_a2 = options.limit) != null ? _a2 : 100, (_b = options.pageToken) != null ? _b : options.cursor);
        }
      );
    }
    get(podId) {
      return this.client.request(() => PodsService.podGet(podId));
    }
    /**
     * The id of the pod an address in names means (`/l/{organization}/{pod}`):
     * the organization's handle, and the pod's name as one word of an address.
     * Answered only for a pod you could already see by name or walk into
     * without asking; every other name is a 404, as a name nobody has is.
     */
    findByName(organization, pod) {
      return this.client.request(() => PodsService.podFindByName(organization, pod));
    }
    /**
     * Make a pod. `config.join_policy` says who may join it (invite-only unless
     * set); `config.auto_join_new_members` makes everyone who joins the
     * organization from now on a member, and needs `ORG_MEMBERS` or `PUBLIC`.
     */
    create(payload) {
      return this.client.request(() => PodsService.podCreate(payload));
    }
    update(podId, payload) {
      return this.client.request(() => PodsService.podUpdate(podId, payload));
    }
    delete(podId) {
      return this.client.request(() => PodsService.podDelete(podId));
    }
    /**
     * Self-join a pod when its join policy (ORG_MEMBERS / PUBLIC) allows it.
     * For invite-only pods, use `podJoinRequests.create(podId)` instead.
     */
    join(podId) {
      return this.client.request(() => PodsService.podJoin(podId));
    }
    /**
     * The templates a Lemma can start from, one card each: what it owns and how
     * that is counted, the kind of work it does (`function`), its face, where
     * its work usually happens, what it brings and the first lines of its plan.
     */
    templates() {
      return this.client.request(() => PodBundleService.podBundleTemplates());
    }
    /**
     * Start a Lemma: a pod that owns something, from a template (`template`,
     * with `due` for a finish line) or from your own words (`outcome` and
     * `name`). Answers the pod, the setup chat its agent sets itself up in
     * (`conversation_id`), and for a template the import bringing its tables,
     * skills and schedules (`import_id`).
     */
    start(payload) {
      return this.client.request(() => PodBundleService.podStart(payload));
    }
  };

  // src/openapi_client/services/PodRolesService.ts
  var PodRolesService = class {
    /**
     * List Pod Roles
     * @param podId
     * @returns PodRoleListResponse Successful Response
     * @throws ApiError
     */
    static podRolesList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/roles",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Pod Role
     * @param podId
     * @param requestBody
     * @returns PodRoleResponse Successful Response
     * @throws ApiError
     */
    static podRolesCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/roles",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Pod Role
     * @param podId
     * @param roleName
     * @returns void
     * @throws ApiError
     */
    static podRolesDelete(podId, roleName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/roles/{role_name}",
        path: {
          "pod_id": podId,
          "role_name": roleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Pod Role
     * @param podId
     * @param roleName
     * @param requestBody
     * @returns PodRoleResponse Successful Response
     * @throws ApiError
     */
    static podRolesUpdate(podId, roleName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/roles/{role_name}",
        path: {
          "pod_id": podId,
          "role_name": roleName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Pod Role Permissions
     * @param podId
     * @param roleName
     * @returns PodRolePermissionsResponse Successful Response
     * @throws ApiError
     */
    static podRolePermissionsGet(podId, roleName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/roles/{role_name}/permissions",
        path: {
          "pod_id": podId,
          "role_name": roleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Replace Pod Role Permissions
     * @param podId
     * @param roleName
     * @param requestBody
     * @returns PodRolePermissionsResponse Successful Response
     * @throws ApiError
     */
    static podRolePermissionsReplace(podId, roleName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/roles/{role_name}/permissions",
        path: {
          "pod_id": podId,
          "role_name": roleName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pod-roles.ts
  var PodRolesNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
      __publicField(this, "permissions", {
        get: (roleName, podId) => this.client.request(() => PodRolesService.podRolePermissionsGet(podId != null ? podId : this.podId(), roleName)),
        replace: (roleName, payload, podId) => this.client.request(
          () => PodRolesService.podRolePermissionsReplace(podId != null ? podId : this.podId(), roleName, payload)
        )
      });
    }
    list(podId) {
      return this.client.request(() => PodRolesService.podRolesList(podId != null ? podId : this.podId()));
    }
    create(payload, podId) {
      return this.client.request(() => PodRolesService.podRolesCreate(podId != null ? podId : this.podId(), payload));
    }
    update(roleName, payload, podId) {
      return this.client.request(() => PodRolesService.podRolesUpdate(podId != null ? podId : this.podId(), roleName, payload));
    }
    delete(roleName, podId) {
      return this.client.request(() => PodRolesService.podRolesDelete(podId != null ? podId : this.podId(), roleName));
    }
  };

  // src/openapi_client/services/AgentSurfacesService.ts
  var AgentSurfacesService = class {
    /**
     * List Available Surfaces
     * The connectable-surface catalog: every surface platform with its connector,
     * supported credential modes, the schema to connect an account, and whether this
     * pod's org can still claim the platform's Lemma-managed bot/number. Otherwise
     * platform-level — no surface need exist.
     * @param podId
     * @returns AvailableSurfacesResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceAvailable(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/available-surfaces",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Send Self Notice
     * Tell the person this request acts for something, in their own channel:
     * a function or agent writing to the person it runs as, or a member writing
     * a note to themselves. There is no recipient to name. A workload needs
     * `channel.notify_self` granted on the pod (`resource_type` `pod`,
     * `resource_name` `/`); a member holds it with `channel.write`. Idempotency
     * and the per-minute cap are the same as for a notice to another member.
     * @param podId
     * @param requestBody
     * @param idempotencyKey
     * @returns NoticeResponse Successful Response
     * @throws ApiError
     */
    static agentNoticeSendSelf(podId, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/members/me/notices",
        path: {
          "pod_id": podId
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          403: `The request acts for nobody in this pod.`,
          404: `The person it acts for is not in this pod.`,
          422: `Validation Error`,
          429: `Too many notices this minute; see Retry-After.`
        }
      });
    }
    /**
     * Send Notice
     * Tell another member of the pod something, in their own channel. A
     * member holds `channel.notify_member` with `channel.write`; a function or
     * agent needs it granted on the pod (`resource_type` `pod`, `resource_name`
     * `/`), and says the line as an agent for the person it runs as. The same
     * `Idempotency-Key` from the same person is the same notice; sent with other
     * text, it is refused (422). At most `NOTICES_PER_MINUTE` a minute for the
     * person, and fewer for one function or agent, whoever it runs for (429,
     * with Retry-After).
     * @param podId
     * @param member The member to tell: a pod member id, user id, or email address.
     * @param requestBody
     * @param idempotencyKey
     * @returns NoticeResponse Successful Response
     * @throws ApiError
     */
    static agentNoticeSend(podId, member, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/members/{member}/notices",
        path: {
          "pod_id": podId,
          "member": member
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          403: `The request acts for nobody in this pod.`,
          404: `Nobody in this pod is that member.`,
          422: `Validation Error`,
          429: `Too many notices this minute; see Retry-After.`
        }
      });
    }
    /**
     * Get Notice
     * A notice the caller sent a member, and where it has gone outside
     * Lemma: each push with its platform and status. Only a notice said for the
     * person the request acts for is found; anybody else's is a 404, like one
     * that does not exist.
     * @param podId
     * @param member The member to tell: a pod member id, user id, or email address.
     * @param messageId
     * @returns NoticeResponse Successful Response
     * @throws ApiError
     */
    static agentNoticeGet(podId, member, messageId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/members/{member}/notices/{message_id}",
        path: {
          "pod_id": podId,
          "member": member,
          "message_id": messageId
        },
        errors: {
          404: `No notice of the caller's to that member.`,
          422: `Validation Error`
        }
      });
    }
    /**
     * List Slack App Workspaces
     * The Slack workspaces this pod's organization lets Lemma create apps in.
     * @param podId
     * @returns SlackAppWorkspaceListResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackAppCreationList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surface-setup/slack/app-creation",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Save Slack Configuration Token
     * Let Lemma create Slack apps in the workspace this token is for.
     * @param podId
     * @param requestBody
     * @returns SlackAppWorkspaceResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackAppCreationSave(podId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/surface-setup/slack/app-creation",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Forget Slack Configuration Token
     * Stop Lemma creating apps there. Apps it already made are not touched.
     *
     * Slack offers no way to revoke a configuration token, so it stays valid at
     * Slack: revoke it on api.slack.com/apps as well.
     * @param podId
     * @param teamId
     * @returns void
     * @throws ApiError
     */
    static agentSurfaceSlackAppCreationForget(podId, teamId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/surface-setup/slack/app-creation/{team_id}",
        path: {
          "pod_id": podId,
          "team_id": teamId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Slack App
     * Create an agent's own Slack app, named after it. What is left is
     * authorising it.
     *
     * One app per agent per workspace: until it is authorised, asking again
     * answers with the same app, and so does the same `Idempotency-Key` from the
     * same member for a day.
     * @param podId
     * @param requestBody
     * @param idempotencyKey
     * @returns SlackAppCreateResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackAppCreate(podId, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/surface-setup/slack/apps",
        path: {
          "pod_id": podId
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          409: `Not set up, the token needs replacing, or busy.`,
          422: `Validation Error`,
          429: `Slack is rate-limiting app creation.`
        }
      });
    }
    /**
     * List Slack Managed Workspaces
     * The Slack workspaces Lemma's own app manages for this pod's organization.
     * @param podId
     * @returns SlackManagedWorkspaceListResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackManagerList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surface-setup/slack/manager",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Bind Slack Manager
     * Make Lemma's own app this workspace's manager. The workspace becomes the
     * organization's, and the person who authorised it is known in Slack.
     *
     * Only for a grant this browser finished signed in as the caller: a consent
     * link somebody else completed is refused.
     * @param podId
     * @param requestBody
     * @returns SlackManagedWorkspaceResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackManagerBind(podId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/surface-setup/slack/manager",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Surface Setup Guide
     * The static pre-creation checklist for a platform (env/OAuth
     * prerequisites) — works before any surface of this platform exists.
     * @param podId
     * @param platform
     * @returns SurfacePlatformSetupGuide Successful Response
     * @throws ApiError
     */
    static agentSurfaceSetupGuide(podId, platform) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surface-setup/{platform}",
        path: {
          "pod_id": podId,
          "platform": platform
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Surfaces
     * List surfaces in the pod. A pod may have several surfaces of the same
     * ``platform`` (different bots/accounts, one per agent); filter by
     * ``platform`` and/or ``agent_name`` to narrow the results.
     * @param podId
     * @param limit
     * @param pageToken
     * @param platform
     * @param agentName
     * @returns AgentSurfaceListResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceList(podId, limit = 100, pageToken, platform, agentName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surfaces",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken,
          "platform": platform,
          "agent_name": agentName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Surface
     * Create a surface. ``name`` defaults to the lowercased platform and is the
     * pod-unique handle the API addresses it by. A second surface of the same
     * platform has to belong to a different agent: one agent reaches a platform in
     * one place — one Slack app, one WhatsApp number, one Telegram bot.
     * @param podId
     * @param requestBody
     * @returns AgentSurfaceResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/surfaces",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Surface
     * @param podId
     * @param surfaceName
     * @returns void
     * @throws ApiError
     */
    static agentSurfaceDelete(podId, surfaceName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/surfaces/{surface_name}",
        path: {
          "pod_id": podId,
          "surface_name": surfaceName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Surface
     * @param podId
     * @param surfaceName
     * @returns AgentSurfaceResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceGet(podId, surfaceName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surfaces/{surface_name}",
        path: {
          "pod_id": podId,
          "surface_name": surfaceName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Surface
     * Partially update a surface. Only fields present in the request are
     * applied; the surface's platform and name are immutable.
     *
     * Passing ``pod_connector`` rebinds the surface to a different SHARED pod
     * connector -- the repair when the account it runs as is withdrawn or
     * expires. The caller must be able to use that connector and its account.
     * @param podId
     * @param surfaceName
     * @param requestBody
     * @returns AgentSurfaceResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceUpdate(podId, surfaceName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/surfaces/{surface_name}",
        path: {
          "pod_id": podId,
          "surface_name": surfaceName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Surface Channels
     * List the channels/groups this surface bot can be configured to respond in.
     *
     * Returns an empty list for platforms without an enumerable channel concept
     * (Telegram groups, WhatsApp, email).
     * @param podId
     * @param surfaceName
     * @returns AvailableSurfaceChannelsResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceChannels(podId, surfaceName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surfaces/{surface_name}/channels",
        path: {
          "pod_id": podId,
          "surface_name": surfaceName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Send Surface Message
     * Proactively send a message to a pod member on this surface.
     *
     * For functions and workflows that message a member on one platform. Reuses
     * the member's existing thread (bots can't cold-DM), and a 404 carries the
     * reason they could not be reached.
     * @param podId
     * @param surfaceName
     * @param requestBody
     * @returns SurfaceSendResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSend(podId, surfaceName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/surfaces/{surface_name}/send",
        path: {
          "pod_id": podId,
          "surface_name": surfaceName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Surface Setup
     * Live setup state for an existing surface: static platform checklist plus
     * webhook URL and admin-consent status. Readable with ``AGENT_READ``; the org's
     * own shared secrets in it are not. For the pre-creation checklist (before any
     * surface exists) use ``GET /pods/{pod_id}/surface-setup/{platform}``.
     * @param podId
     * @param surfaceName
     * @returns SurfaceSetupResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSetup(podId, surfaceName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/surfaces/{surface_name}/setup",
        path: {
          "pod_id": podId,
          "surface_name": surfaceName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Start Telegram Managed Bot Setup
     * @param podId
     * @param requestBody
     * @returns TelegramManagedBotSetupResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceTelegramManagedStart(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/telegram-bot-setups",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Telegram Managed Bot Setup
     * @param podId
     * @param setupId
     * @returns TelegramManagedBotSetupResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceTelegramManagedGet(podId, setupId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/telegram-bot-setups/{setup_id}",
        path: {
          "pod_id": podId,
          "setup_id": setupId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Identity Link
     * A one-time code that proves, once confirmed, a Telegram account is the
     * caller's. Ten minutes long, one use.
     * @param podId
     * @param requestBody
     * @returns IdentityLinkResponse Successful Response
     * @throws ApiError
     */
    static telegramIdentityLinkCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/telegram-identity-links",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Identity Link
     * Whether the caller's code was opened yet, and from which account.
     * @param podId
     * @param code
     * @returns IdentityLinkStatusResponse Successful Response
     * @throws ApiError
     */
    static telegramIdentityLinkGet(podId, code) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/telegram-identity-links/{code}",
        path: {
          "pod_id": podId,
          "code": code
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Confirm Identity Link
     * The account the code was opened from is the caller's: bind it.
     * @param podId
     * @param code
     * @returns TelegramAccountResponse Successful Response
     * @throws ApiError
     */
    static telegramIdentityLinkConfirm(podId, code) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/telegram-identity-links/{code}/confirm",
        path: {
          "pod_id": podId,
          "code": code
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Decline Identity Link
     * The account the code was opened from is not the caller's: spend it.
     * @param podId
     * @param code
     * @returns void
     * @throws ApiError
     */
    static telegramIdentityLinkDecline(podId, code) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/telegram-identity-links/{code}/decline",
        path: {
          "pod_id": podId,
          "code": code
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Widgets
     * @param podId
     * @returns WebWidgetListResponse Successful Response
     * @throws ApiError
     */
    static agentWebWidgetList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/web-widgets",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Widget
     * @param podId
     * @param requestBody
     * @returns WebWidgetCreatedResponse Successful Response
     * @throws ApiError
     */
    static agentWebWidgetCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/web-widgets",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Widget
     * @param podId
     * @param widgetId
     * @returns void
     * @throws ApiError
     */
    static agentWebWidgetDelete(podId, widgetId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/web-widgets/{widget_id}",
        path: {
          "pod_id": podId,
          "widget_id": widgetId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Widget
     * @param podId
     * @param widgetId
     * @param requestBody
     * @returns WebWidgetResponse Successful Response
     * @throws ApiError
     */
    static agentWebWidgetUpdate(podId, widgetId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/web-widgets/{widget_id}",
        path: {
          "pod_id": podId,
          "widget_id": widgetId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Reissue Widget
     * Mint a new signing secret. Tokens signed with the old one stop working.
     *
     * So do the sessions they started: a host session is the old secret's word
     * for who somebody is, and a secret is reissued because that word is no
     * longer trusted.
     * @param podId
     * @param widgetId
     * @returns WebWidgetSecretResponse Successful Response
     * @throws ApiError
     */
    static agentWebWidgetReissue(podId, widgetId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/web-widgets/{widget_id}/secret",
        path: {
          "pod_id": podId,
          "widget_id": widgetId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Slack Install Availability
     * Whether Lemma's own Slack app is set up on this server, so "Add to
     * Slack" can work -- checked before a person with no organization is given
     * one for it.
     * @returns SlackInstallAvailabilityResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackInstallAvailability() {
      return request(OpenAPI, {
        method: "GET",
        url: "/surface-setup/slack/install"
      });
    }
    /**
     * Start Slack Install Flow
     * Add Lemma to a Slack workspace from "Add to Slack", for this organization.
     *
     * Answers with Slack's consent page for Lemma's own app, asking for its bot
     * alone. Refused before anything is made when Slack isn't set up here, or
     * the caller may not add the organization's installs. When the grant comes
     * back to this same signed-in browser, the workspace becomes the
     * organization's and Lemma's app says hello there; a grant finished anywhere
     * else adopts nothing.
     * @param requestBody
     * @returns SlackInstallResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackInstallStart(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/surface-setup/slack/install",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Slack App Manifest
     * The Slack app manifest to paste when running your own Slack app.
     *
     * Served rather than copied out of the repo so the URLs always match the
     * deployment answering this request, and the scopes always match the code
     * that will consume the events.
     *
     * Signed-in access is the only gate, and that is enough: every value in here
     * is already public — this deployment's URLs and the scopes its own code
     * asks for. It carries no credential and reveals nothing about a pod: the
     * agent name is supplied by the caller and echoed back, never read from one.
     * @param agentName Name the app after this agent, so a bot made for one agent arrives already called by its name. Defaults to Lemma.
     * @returns any Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackManifest(agentName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/surface-setup/slack/manifest",
        query: {
          "agent_name": agentName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Start Slack Sign In
     * Start Sign in with Slack for the signed-in person, to prove they are the
     * Slack user their App Home's link was for.
     *
     * Connects nothing. The callback connects only when it sees this same Lemma
     * session and Slack names this same Slack user and workspace.
     * @param requestBody
     * @returns SlackSignInResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSlackPersonSignIn(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/surface-setup/slack/people/sign-in",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pod-surfaces.ts
  var PodSurfacesNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    /**
     * The connectable-surface catalog for a pod: every platform with its
     * connector, supported credential modes, the schema to connect an account,
     * and whether the org can still claim the platform's Lemma-managed
     * bot/number. Platform-level — no surface need exist.
     */
    available(podId) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceAvailable(podId)
      );
    }
    list(podId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return AgentSurfacesService.agentSurfaceList(
            podId,
            (_a2 = options.limit) != null ? _a2 : 100,
            (_b = options.pageToken) != null ? _b : options.cursor,
            options.platform,
            options.agentName
          );
        }
      );
    }
    create(podId, payload) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceCreate(podId, payload)
      );
    }
    startTelegramBotSetup(podId, payload) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceTelegramManagedStart(podId, payload)
      );
    }
    getTelegramBotSetup(podId, setupId) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceTelegramManagedGet(podId, setupId)
      );
    }
    update(podId, surfaceName, payload) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceUpdate(podId, surfaceName, payload)
      );
    }
    get(podId, surfaceName) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceGet(podId, surfaceName)
      );
    }
    delete(podId, surfaceName) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceDelete(podId, surfaceName)
      );
    }
    send(podId, surfaceName, payload) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSend(podId, surfaceName, payload)
      );
    }
    setup(podId, surfaceName) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSetup(podId, surfaceName)
      );
    }
    /** Pre-creation platform checklist — works before any surface exists. */
    setupGuide(podId, platform) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSetupGuide(podId, platform)
      );
    }
    channels(podId, surfaceName) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceChannels(podId, surfaceName)
      );
    }
    /**
     * The Slack app manifest to paste when an org runs its own Slack app, with
     * this deployment's event and OAuth callback URLs already substituted.
     * Served rather than copied from the repo so the URLs match the deployment
     * answering, and the scopes match the code consuming the events.
     *
     * Takes no pod: it describes the deployment, and it is what you need before
     * you have anything to scope it to — the app it creates is what issues the
     * client id that connects the account a surface is built on.
     *
     * `agentName` names the app after one agent, for a bot that answers as that
     * agent alone. One Slack app is one bot user, so this is the only chance to
     * set the name without a person editing it in Slack afterwards.
     */
    slackManifest(agentName) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackManifest(agentName)
      );
    }
    /**
     * The Slack workspaces this pod's organization lets Lemma create apps in --
     * one per saved app configuration token. Carries no token. `can_manage` says
     * whether the caller may save tokens and create apps (an organization owner
     * or editor); others are shown no workspace.
     */
    slackAppWorkspaces(podId) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackAppCreationList(podId)
      );
    }
    /**
     * Let Lemma create Slack apps in a workspace, from the refresh token of an
     * app configuration token (api.slack.com/apps → Your App Configuration
     * Tokens). Lemma rotates it at once, which proves it works and names the
     * workspace. Needs the right to manage the org's connector installs.
     */
    saveSlackConfigurationToken(podId, request2) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackAppCreationSave(podId, request2)
      );
    }
    /**
     * Stop Lemma creating apps in that workspace. Apps it made are untouched,
     * and the token stays valid at Slack until revoked there.
     */
    forgetSlackConfigurationToken(podId, teamId) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackAppCreationForget(podId, teamId)
      );
    }
    /**
     * Create an agent's own Slack app (the pod's own agent unless `agent_id` is
     * given), named after it, and register its credentials as the org's own
     * install. Authorise that install (`auth_config_id`) to finish. Asking again
     * for the same agent and workspace answers with the same app until it is
     * authorised, and so does the same `idempotencyKey` for a day.
     */
    createSlackApp(podId, request2, idempotencyKey) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackAppCreate(podId, request2, idempotencyKey)
      );
    }
    /**
     * The Slack workspaces Lemma's own app manages for this pod's organization.
     * Lemma's app answers nobody: it is where a workspace sees its teammates,
     * adds one, and hands one a channel.
     */
    slackManagedWorkspaces(podId) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackManagerList(podId)
      );
    }
    /**
     * Make Lemma's own app the manager of the workspace an account authorised it
     * in. The workspace becomes the organization's, and the person who
     * authorised it is known in Slack from then on. Only for a grant this
     * browser finished signed in as the caller.
     */
    bindSlackManager(podId, request2) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackManagerBind(podId, request2)
      );
    }
    /**
     * Start Sign in with Slack for the signed-in person, to prove they are the
     * Slack user their App Home's "Connect your Lemma account" link was for.
     * Returns Slack's sign-in page; the callback connects only when it sees this
     * same Lemma session and Slack names that same Slack user and workspace.
     */
    startSlackSignIn(request2) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackPersonSignIn(request2)
      );
    }
    /**
     * Whether Lemma's own Slack app is set up on this server, so "Add to Slack"
     * can work. Ask before giving anybody an organization for it.
     */
    slackInstallAvailability() {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackInstallAvailability()
      );
    }
    /**
     * Add Lemma's own Slack app to a workspace for an organization, from "Add
     * to Slack" rather than from a pod. Answers with Slack's consent page (bot
     * scopes only), refused before anything is made when Slack isn't set up
     * here or the caller may not add the organization's installs. A grant
     * finished in a browser not signed in as the caller adopts nothing.
     */
    startSlackInstall(request2) {
      return this.client.request(
        () => AgentSurfacesService.agentSurfaceSlackInstallStart(request2)
      );
    }
  };

  // src/openapi_client/services/AgentAsksService.ts
  var AgentAsksService = class {
    /**
     * List Pods This Pod Can Ask
     * The other pods this pod's assistant can ask: those the caller is also a member of, which it asks as the caller, and those connected to this pod, which it can ask with nobody present.
     * @param podId
     * @returns AskablePodListResponse Successful Response
     * @throws ApiError
     */
    static agentAskablePodList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/askable-pods",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Pods That Can Ask This Pod
     * The other pods connected to this one: each may ask this pod's assistant with nobody present, and read what is Public here plus what this pod shared with it.
     * @param podId
     * @returns PodLinkListResponse Successful Response
     * @throws ApiError
     */
    static agentPodLinkList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/pod-links",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Disconnect A Pod From This One
     * Stop another pod asking this one, and take back what it was shared.
     * @param podId
     * @param askingPodId
     * @returns void
     * @throws ApiError
     */
    static agentPodLinkDisconnect(podId, askingPodId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/pod-links/{asking_pod_id}",
        path: {
          "pod_id": podId,
          "asking_pod_id": askingPodId
        },
        errors: {
          403: `The caller can't manage members of this pod`,
          404: `That pod is not connected to this one`,
          422: `Validation Error`
        }
      });
    }
    /**
     * Connect A Pod To This One
     * Let another pod in this organization ask this one, sharing the tables and folders named for reading. Connecting again replaces what is shared. Needs pod.member.manage here, and membership of the other pod; the caller looks after the link.
     * @param podId
     * @param askingPodId
     * @param requestBody
     * @returns void
     * @throws ApiError
     */
    static agentPodLinkConnect(podId, askingPodId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/pod-links/{asking_pod_id}",
        path: {
          "pod_id": podId,
          "asking_pod_id": askingPodId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `Something named can't be shared, or not for that`,
          403: `The caller can't manage members of this pod`,
          409: `The two pods can't be connected: another organization, the same pod, or the caller isn't in the other pod`,
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/pod-links.ts
  var PodLinksNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    /** The other pods this pod's assistant can ask, and how. */
    askable(podId) {
      return this.client.request(() => AgentAsksService.agentAskablePodList(podId));
    }
    /** The other pods connected to this one, with what each was shared. */
    list(podId) {
      return this.client.request(() => AgentAsksService.agentPodLinkList(podId));
    }
    /** Let `askingPodId` ask `podId`, reading what is named here as well as what is Public. */
    connect(podId, askingPodId, shares = {}) {
      var _a2, _b;
      const body = {
        shares: [
          ...((_a2 = shares.tables) != null ? _a2 : []).map((name) => ({
            resource_type: "datastore_table",
            resource_name: name,
            permission_ids: ["datastore.table.read", "datastore.record.read"]
          })),
          ...((_b = shares.folders) != null ? _b : []).map((path) => ({
            resource_type: "folder",
            resource_name: path,
            permission_ids: ["folder.read"]
          }))
        ]
      };
      return this.client.request(
        () => AgentAsksService.agentPodLinkConnect(podId, askingPodId, body)
      );
    }
    /** Stop `askingPodId` asking `podId`, and take back what it was shared. */
    disconnect(podId, askingPodId) {
      return this.client.request(
        () => AgentAsksService.agentPodLinkDisconnect(podId, askingPodId)
      );
    }
  };

  // src/openapi_client/services/ChannelsService.ts
  var ChannelsService = class {
    /**
     * List Blocks
     * Everybody the reader blocked in this pod, newest first.
     * @param podId
     * @returns BlocksResponse Successful Response
     * @throws ApiError
     */
    static channelBlockList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/blocks",
        path: {
          "pod_id": podId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Unblock Person
     * Lift a block: their lines read as anybody's again, the old ones too. A
     * contact since merged is unblocked as the one they became, as blocking
     * them was; one since forgotten, by the id given.
     * @param podId
     * @param kind
     * @param personId
     * @returns void
     * @throws ApiError
     */
    static channelBlockRemove(podId, kind, personId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/blocks/{kind}:{person_id}",
        path: {
          "pod_id": podId,
          "kind": kind,
          "person_id": personId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Block Person
     * Block a member or a contact, for the reader alone. Blocking somebody
     * already blocked changes nothing. A reader keeps at most `MAX_BLOCKS` here
     * (409 `BLOCK_LIMIT`).
     * @param podId
     * @param kind
     * @param personId
     * @returns BlockResponse Successful Response
     * @throws ApiError
     */
    static channelBlockAdd(podId, kind, personId) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/blocks/{kind}:{person_id}",
        path: {
          "pod_id": podId,
          "kind": kind,
          "person_id": personId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * List Channels
     * The channels the reader may see, most recently active first, each with
     * what is new in it for them and its last line.
     * @param podId
     * @param kind
     * @param archived
     * @param contactId Only this contact's channel.
     * @param assignee `me`, or a member's user id: contacts' channels assigned to them.
     * @param unassigned
     * @param status
     * @param needsPerson Only contacts' channels waiting on a person: open, unassigned, and the agent off or asking for one.
     * @param joined Only channels the reader is in.
     * @param sourceSurface A bot's surface name: only the groups it is in, each with its `source_settings`. Takes reading the bot.
     * @param cursor
     * @param limit
     * @returns ChannelListResponse Successful Response
     * @throws ApiError
     */
    static channelList(podId, kind, archived = false, contactId, assignee, unassigned = false, status, needsPerson = false, joined = false, sourceSurface, cursor, limit = 50) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels",
        path: {
          "pod_id": podId
        },
        query: {
          "kind": kind,
          "archived": archived,
          "contact_id": contactId,
          "assignee": assignee,
          "unassigned": unassigned,
          "status": status,
          "needs_person": needsPerson,
          "joined": joined,
          "source_surface": sourceSurface,
          "cursor": cursor,
          "limit": limit
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Create Channel
     * A group made in Lemma: public unless asked otherwise, with its maker as
     * its owner and the members and agents named in it. The same
     * `Idempotency-Key` from the same member returns the group it made; sent
     * with another title, topic or visibility, it is refused (422).
     * @param podId
     * @param requestBody
     * @param idempotencyKey
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelCreate(podId, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels",
        path: {
          "pod_id": podId
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Create My Channel
     * Make the reader's own channel with the pod; 200 with it if it exists.
     * @param podId
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelMeCreate(podId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/me",
        path: {
          "pod_id": podId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Delete Channel
     * Delete a group made in Lemma, and its timeline: its owners' or an
     * admin's. A channel an outside place feeds is archived instead.
     * @param podId
     * @param channelId
     * @returns void
     * @throws ApiError
     */
    static channelDelete(podId, channelId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/channels/{channel_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Get Channel
     * One channel, with the places it is fed from, its members and agents,
     * and how the reader hears of it.
     * @param podId
     * @param channelId
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelGet(podId, channelId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Update Channel
     * Change exactly the fields named; `null` clears.
     *
     * A group: `title`, `topic`, `visibility`, `archived`, `answers_shared`
     * (whether agents' answers made with the asker's access are read by
     * everybody here, or kept to the asker until they share one) -- its
     * owners' or an admin's. A contact's channel: `agents_answer`, `hand_back_after_hours`,
     * `status`, `assignee` -- for who may write to contacts. Switching the agent
     * on hands the contact back to it now: nobody is assigned.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelUpdate(podId, channelId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/channels/{channel_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Add Members
     * Add members of the pod, and the pod's agents, to a group. An agent
     * already in it answers as now asked.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelMemberAdd(podId, channelId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/members",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Leave Channel
     * Leave a channel. Leaving one not joined is nothing; a member's own
     * channel cannot be left, nor a private group by the last person in it (409
     * `LAST_MEMBER`). A group's last owner leaving hands it to whoever has been
     * in it longest.
     * @param podId
     * @param channelId
     * @returns void
     * @throws ApiError
     */
    static channelMemberLeave(podId, channelId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/channels/{channel_id}/members/me",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Update My Membership
     * How the reader hears of this channel's lines outside the app. Absent is
     * unchanged; `null` clears `notify_via` (the pod's rule) and `muted_until`.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelMemberMeUpdate(podId, channelId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/channels/{channel_id}/members/me",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Join Channel
     * Join a channel the reader may see: a public group, or -- holding
     * `contact.read` -- a contact's channel. Holding `channel.manage`, a private
     * group too, on request: how a pod admin finds and takes over a group nobody
     * let them into; it is logged. Joining one already joined is nothing.
     * @param podId
     * @param channelId
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelMemberJoin(podId, channelId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/members/me",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Remove Member
     * Take somebody out of a group -- its owners' or an editor's -- or leave a
     * channel oneself. A group keeps an owner, and a private one somebody in it
     * (409 `LAST_OWNER`, `LAST_MEMBER`): its last owner leaving hands it on.
     * @param podId
     * @param channelId
     * @param kind
     * @param memberId
     * @returns void
     * @throws ApiError
     */
    static channelMemberRemove(podId, channelId, kind, memberId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/channels/{channel_id}/members/{kind}:{member_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "kind": kind,
          "member_id": memberId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Update Member
     * A person's role (`owner` or `member`), or when an agent answers.
     * @param podId
     * @param channelId
     * @param kind
     * @param memberId
     * @param requestBody
     * @returns ChannelDetailResponse Successful Response
     * @throws ApiError
     */
    static channelMemberUpdate(podId, channelId, kind, memberId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/channels/{channel_id}/members/{kind}:{member_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "kind": kind,
          "member_id": memberId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * List Messages
     * The timeline, oldest first: the newest page, the page before
     * `before_seq`, or the page after `after_seq`. A thread's replies are not in
     * it; its first line counts them.
     * @param podId
     * @param channelId
     * @param beforeSeq
     * @param afterSeq
     * @param limit
     * @returns ChannelMessagesResponse Successful Response
     * @throws ApiError
     */
    static channelMessageList(podId, channelId, beforeSeq, afterSeq, limit = 50) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}/messages",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        query: {
          "before_seq": beforeSeq,
          "after_seq": afterSeq,
          "limit": limit
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Post Message
     * Write in the channel. A reply goes where its thread is; otherwise to
     * the place named, or the one the channel last heard from -- unless it is a
     * note to members. Naming somebody who cannot see the channel is refused.
     *
     * Needs `channel.post` on the channel, which a member holds with
     * `channel.write`. An agent or function may be granted it on one group
     * channel (`resource_type` `channel`, `resource_name` the channel's id); its
     * line is said by the agent (a function's by the pod's agent) for the person
     * it runs as, who must be able to see the channel, and it counts against the
     * same per-minute limit as a notice (429).
     * @param podId
     * @param channelId
     * @param requestBody
     * @param idempotencyKey
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    static channelMessagePost(podId, channelId, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/messages",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Delete Message
     * Delete a line: it keeps its place, saying nothing. One's own, an
     * agent's answer made for you -- or, for who may change the channel,
     * anybody's, shown as removed by them. A copy sent outside Lemma is deleted
     * there too on Slack, Teams and Telegram; elsewhere it stays, and the line's
     * sends say so.
     * @param podId
     * @param channelId
     * @param messageId
     * @returns void
     * @throws ApiError
     */
    static channelMessageDelete(podId, channelId, messageId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Edit Message
     * Change what one's own line says: absent is unchanged, `null` parts
     * clears them. A copy already sent outside stays as sent.
     * @param podId
     * @param channelId
     * @param messageId
     * @param requestBody
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    static channelMessageUpdate(podId, channelId, messageId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Answer Question
     * Answer what this line asks the reader: a question, an approval (which
     * needs a `decision`), a form. Only the person it waits on may -- and an
     * approval, or an agent's paused question, only by their own hand: an agent
     * calling with a token delegated by them is refused, as its tool is.
     *
     * No session is held across the answer: what asked takes it in its own -- a
     * run resumed, a form submitted -- and may call out to do so.
     * @param podId
     * @param channelId
     * @param messageId
     * @param requestBody
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    static channelMessageAnswer(podId, channelId, messageId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/answer",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * List Deliveries
     * Where a line went outside Lemma, and what became of each send. A push
     * to a member is shown only to that member.
     * @param podId
     * @param channelId
     * @param messageId
     * @returns DeliveriesResponse Successful Response
     * @throws ApiError
     */
    static channelDeliveryList(podId, channelId, messageId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/deliveries",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Retry Delivery
     * Try a failed or given-up send again, now. A send to a place: for who
     * wrote the line, or may change the channel -- anybody else who reads the
     * line is refused. A push to a member: theirs alone, as only they see it.
     * It is one more try: a send that fails again on its last is given up.
     * @param podId
     * @param channelId
     * @param messageId
     * @param deliveryId
     * @returns DeliveryResponse Successful Response
     * @throws ApiError
     */
    static channelDeliveryRetry(podId, channelId, messageId, deliveryId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/deliveries/{delivery_id}/retry",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId,
          "delivery_id": deliveryId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Line File
     * A file a line shares, for a reader of the line: read as its writer
     * reads it. Gone with the line, or once its writer can no longer read it.
     * @param podId
     * @param channelId
     * @param messageId
     * @param fileId
     * @returns binary The file's bytes
     * @throws ApiError
     */
    static channelMessageFile(podId, channelId, messageId, fileId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/files/{file_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId,
          "file_id": fileId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Report Line
     * Report a line to the team that runs Lemma: why, and anything to add.
     * Reporting it again replaces the reader's report. The writer is not told.
     * Not a line from somebody the reader blocked, which they are not shown
     * (422): they unblock them first.
     * @param podId
     * @param channelId
     * @param messageId
     * @param requestBody
     * @returns ChannelReportResponse Successful Response
     * @throws ApiError
     */
    static channelMessageReport(podId, channelId, messageId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/report",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Share Message
     * Share an agent's answer made with your own access with everybody in the
     * channel. Until then only you read it; the others are shown that it was
     * given. Yours alone to share; sharing it again changes nothing. One that
     * waited for your OK, because people outside the pod read the group, is
     * posted there now -- which an agent acting for you may not do.
     * @param podId
     * @param channelId
     * @param messageId
     * @returns ChannelMessageResponse Successful Response
     * @throws ApiError
     */
    static channelMessageShare(podId, channelId, messageId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/share",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * List Thread
     * A thread: its first line, and a page of its replies, oldest first
     * within it -- from the start, after `after_seq`, before `before_seq`, or
     * (`newest`) the latest.
     * @param podId
     * @param channelId
     * @param messageId
     * @param afterSeq
     * @param beforeSeq
     * @param newest The newest page of replies, rather than the first.
     * @param limit
     * @returns ThreadResponse Successful Response
     * @throws ApiError
     */
    static channelMessageThread(podId, channelId, messageId, afterSeq, beforeSeq, newest = false, limit = 50) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}/messages/{message_id}/thread",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "message_id": messageId
        },
        query: {
          "after_seq": afterSeq,
          "before_seq": beforeSeq,
          "newest": newest,
          "limit": limit
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Mark Read
     * The reader has seen the timeline up to line `seq`: it never goes back,
     * and never past the newest line. Lines of the timeline naming them up to
     * it are read too; replies naming them are not -- with `thread_root_id`,
     * the reader has seen that thread up to `seq`, and what named them there is
     * read, while the timeline's `read_seq` stays where it was.
     * @param podId
     * @param channelId
     * @param requestBody
     * @returns ReadResponse Successful Response
     * @throws ApiError
     */
    static channelRead(podId, channelId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/{channel_id}/read",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * List Table Grants
     * The tables the group's people outside the pod may read or add to --
     * those the caller may read themselves.
     * @param podId
     * @param channelId
     * @returns TableGrantsResponse Successful Response
     * @throws ApiError
     */
    static channelTableGrantList(podId, channelId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}/table-grants",
        path: {
          "pod_id": podId,
          "channel_id": channelId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Remove Table Grant
     * The group no longer reads or adds to the table. Whoever may manage the
     * group may take it back, whether or not they can read the table.
     * @param podId
     * @param channelId
     * @param tableName
     * @returns void
     * @throws ApiError
     */
    static channelTableGrantRemove(podId, channelId, tableName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/channels/{channel_id}/table-grants/{table_name}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "table_name": tableName
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Set Table Grant
     * Give the group these columns of the table to read, and those to fill.
     *
     * Everybody in the group reads what is granted -- the people outside the
     * pod included -- through the granting member's own access. A person's act:
     * an agent or a function, which may be reading what strangers wrote in the
     * group, is refused (403).
     * @param podId
     * @param channelId
     * @param tableName
     * @param requestBody
     * @returns TableGrantResponse Successful Response
     * @throws ApiError
     */
    static channelTableGrantSet(podId, channelId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/channels/{channel_id}/table-grants/{table_name}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Get Inbox
     * What is new for the reader across the pod: the badges, the questions
     * waiting on them, the unread lines naming them -- newest first -- and the
     * contacts waiting on a reply.
     * @param podId
     * @returns InboxResponse Successful Response
     * @throws ApiError
     */
    static channelInboxGet(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/inbox",
        path: {
          "pod_id": podId
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
    /**
     * Search
     * Lines matching every word, newest first, in the channels the reader
     * sees -- or in one of them -- each with its rank and the words around the
     * match. An answer withheld from the reader is not found by what it said.
     * @param podId
     * @param q
     * @param channelId
     * @param kind Only channels of this kind.
     * @param senderKind Only lines said by this person: with `sender_id`.
     * @param senderId A member's user id, a contact's id or an agent's id.
     * @param since Said at or after.
     * @param until Said before.
     * @param archived Search archived channels too.
     * @param cursor
     * @param limit
     * @returns SearchResponse Successful Response
     * @throws ApiError
     */
    static channelSearch(podId, q, channelId, kind, senderKind, senderId, since, until, archived = false, cursor, limit = 30) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/search",
        path: {
          "pod_id": podId
        },
        query: {
          "q": q,
          "channel_id": channelId,
          "kind": kind,
          "sender_kind": senderKind,
          "sender_id": senderId,
          "since": since,
          "until": until,
          "archived": archived,
          "cursor": cursor,
          "limit": limit
        },
        errors: {
          400: `A cursor this API did not give.`,
          403: `Not allowed: \`INSUFFICIENT_PERMISSION\`.`,
          404: `Not there, or not the reader's to see: \`CHANNEL_NOT_FOUND\`, \`LINE_NOT_FOUND\`, \`MEMBER_NOT_FOUND\` ...`,
          409: `Not in this channel's state: \`CHANNEL_ARCHIVED\`, \`WRONG_CHANNEL_KIND\`, \`LAST_OWNER\`, \`LAST_MEMBER\`, \`NOT_JOINED\`, \`CHANNEL_CONFLICT\`.`,
          422: `The request cannot be done as asked: \`VALIDATION_ERROR\`.`
        }
      });
    }
  };

  // src/openapi_client/services/ChannelSourcesService.ts
  var ChannelSourcesService = class {
    /**
     * Telegram Link
     * A one-use link that adds the pod's Telegram bot to a group the caller picks.
     *
     * The group becomes a GROUP channel, the caller's to answer for. Which
     * Telegram account is theirs is still their profile's to say: a link is
     * easily passed on, so the one that used it is never taken for them. The link
     * works for an hour.
     * @param podId
     * @param requestBody
     * @returns TelegramLinkResponse Successful Response
     * @throws ApiError
     */
    static channelTelegramLinkCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/telegram-links",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Start Whatsapp Group
     * Start a WhatsApp group with the pod's bot in it, answered for by the caller.
     *
     * It is a new GROUP channel's source: the channel is made with it, and its
     * id is `channel_id`. WhatsApp confirms the group moments later: it comes
     * back ``pending``, and its invite link appears once confirmed. Telegram and
     * Slack cannot create groups for a bot; add the bot to one of theirs instead.
     * The same `Idempotency-Key` from the same member answers with the group it
     * started, for a day.
     * @param podId
     * @param requestBody
     * @param idempotencyKey
     * @returns SourceSettingsResponse Successful Response
     * @throws ApiError
     */
    static channelWhatsappGroupStart(podId, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/channels/whatsapp-groups",
        path: {
          "pod_id": podId
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          409: `A start with that Idempotency-Key is still running.`,
          422: `Validation Error`,
          429: `The member has started as many groups as a day allows.`
        }
      });
    }
    /**
     * Get Source
     * A group source's settings: who answers its outsiders, and from what.
     * @param podId
     * @param channelId
     * @param sourceId
     * @returns SourceSettingsDetailResponse Successful Response
     * @throws ApiError
     */
    static channelSourceGet(podId, channelId, sourceId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/channels/{channel_id}/sources/{source_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "source_id": sourceId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Source
     * Switch outsiders on or off in one group, take it over (`owner: "me"`),
     * or say whether agents' answers wait for an OK there (`confirm_answers`,
     * which `null` leaves to who is in the group). Absent is unchanged.
     *
     * The member who answers for the group may; so may anybody who configures the
     * bot when nobody in the pod answers for it, and an admin of the pod, whose
     * change the member is told about.
     * @param podId
     * @param channelId
     * @param sourceId
     * @param requestBody
     * @returns SourceSettingsResponse Successful Response
     * @throws ApiError
     */
    static channelSourceUpdate(podId, channelId, sourceId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/channels/{channel_id}/sources/{source_id}",
        path: {
          "pod_id": podId,
          "channel_id": channelId,
          "source_id": sourceId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/channel-sources.ts
  var ChannelSourcesNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    /** The groups one bot is in, as channels, each with its `source_settings`;
     *  most recently active first. Pass `next_cursor` back as `cursor`. */
    list(podId, surfaceName, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return ChannelsService.channelList(
            podId,
            void 0,
            // kind
            false,
            void 0,
            void 0,
            false,
            void 0,
            false,
            // needsPerson
            false,
            // joined
            surfaceName,
            options.cursor,
            (_a2 = options.limit) != null ? _a2 : 50
          );
        }
      );
    }
    /** A group source's settings: who answers its outsiders, and from what. */
    get(podId, channelId, sourceId) {
      return this.client.request(
        () => ChannelSourcesService.channelSourceGet(podId, channelId, sourceId)
      );
    }
    /** Switch outsiders on or off in one group, or take it over
     *  (`owner: "me"`). Absent is unchanged. */
    update(podId, channelId, sourceId, payload) {
      return this.client.request(
        () => ChannelSourcesService.channelSourceUpdate(podId, channelId, sourceId, payload)
      );
    }
    /** Start a WhatsApp group with the pod's bot in it: a new group channel
     *  (`channel_id`). The same `idempotencyKey` answers with the group it started. */
    startWhatsAppGroup(podId, payload, options = {}) {
      return this.client.request(
        () => ChannelSourcesService.channelWhatsappGroupStart(podId, payload, options.idempotencyKey)
      );
    }
    /** A one-use, hour-long Telegram link that adds the bot to a group. */
    telegramLink(podId, surfaceName) {
      return this.client.request(
        () => ChannelSourcesService.channelTelegramLinkCreate(podId, { surface_name: surfaceName })
      );
    }
    /** A ten-minute code proving, once confirmed, a Telegram account is the
     *  caller's. With `contactId`, only that person's account may open it. */
    identityLink(podId, surfaceId, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return AgentSurfacesService.telegramIdentityLinkCreate(podId, {
            surface_id: surfaceId,
            contact_id: (_a2 = options.contactId) != null ? _a2 : null
          });
        }
      );
    }
    /** Whether the caller's code was opened, and from which account. */
    identityLinkStatus(podId, code) {
      return this.client.request(() => AgentSurfacesService.telegramIdentityLinkGet(podId, code));
    }
    /** The account that opened the code is the caller's: bind it. */
    confirmIdentityLink(podId, code) {
      return this.client.request(
        () => AgentSurfacesService.telegramIdentityLinkConfirm(podId, code)
      );
    }
    /** The tables a group's people outside the pod may read or add to. */
    tableGrants(podId, channelId) {
      return this.client.request(() => ChannelsService.channelTableGrantList(podId, channelId));
    }
    /** Give a group a table: the columns everybody there may read, and those
     *  they may fill in a new row. Everybody in the group reads what is granted. */
    setTableGrant(podId, channelId, table, grant) {
      return this.client.request(
        () => ChannelsService.channelTableGrantSet(podId, channelId, table, {
          read_columns: grant.readColumns,
          add_columns: grant.addColumns
        })
      );
    }
    /** The group no longer reads or adds to the table. */
    removeTableGrant(podId, channelId, table) {
      return this.client.request(
        () => ChannelsService.channelTableGrantRemove(podId, channelId, table)
      );
    }
    /** The account that opened the code is not the caller's: spend it. */
    declineIdentityLink(podId, code) {
      return this.client.request(
        () => AgentSurfacesService.telegramIdentityLinkDecline(podId, code)
      );
    }
  };

  // src/namespaces/channels.ts
  function seats(agents) {
    return (agents != null ? agents : []).map(
      (agent) => typeof agent === "string" ? { id: agent } : { id: agent.id, ...agent.answers ? { answers: agent.answers } : {} }
    );
  }
  var ChannelsNamespace = class {
    constructor(client, http) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      /** A group channel's sources from the bot's side, and bringing the bot into
       *  a group (a WhatsApp group, a Telegram link). */
      __publicField(this, "sources");
      this.sources = new ChannelSourcesNamespace(client);
    }
    // -- channels ---------------------------------------------------------------
    /** The channels the caller may see, most recently active first, each with
     *  what is new in it for them and its last line. `assignee` is `me` or a
     *  member's user id; `sourceSurface` (a bot's surface name) keeps the groups
     *  that bot is in, each with its `source_settings`. Pass `next_cursor` back
     *  as `cursor` for the next page. */
    list(podId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b, _c, _d, _e;
          return ChannelsService.channelList(
            podId,
            options.kind,
            (_a2 = options.archived) != null ? _a2 : false,
            options.contactId,
            options.assignee,
            (_b = options.unassigned) != null ? _b : false,
            options.status,
            (_c = options.needsPerson) != null ? _c : false,
            (_d = options.joined) != null ? _d : false,
            options.sourceSurface,
            options.cursor,
            (_e = options.limit) != null ? _e : 50
          );
        }
      );
    }
    /** Make a group in Lemma, with the caller as its owner and the members (user
     *  ids) and agents named in it. The same `idempotencyKey` returns the group
     *  it made. */
    create(podId, body, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return ChannelsService.channelCreate(
            podId,
            {
              ...body,
              members: (_a2 = body.members) != null ? _a2 : [],
              agents: seats(body.agents),
              visibility: body.visibility
            },
            options.idempotencyKey
          );
        }
      );
    }
    /** One channel, with the places it is fed from, its members and agents, and
     *  how the caller hears of it. */
    get(podId, channelId) {
      return this.client.request(() => ChannelsService.channelGet(podId, channelId));
    }
    /** The caller's own channel with the pod, made if it is not there yet. */
    openMine(podId) {
      return this.client.request(() => ChannelsService.channelMeCreate(podId));
    }
    /** Change exactly the fields present; `null` clears. A group: `title`,
     *  `topic`, `visibility`, `archived`, `answers_shared` (on, the default:
     *  an agent's answer made with the asker's own access is read by everybody
     *  in it; off, by the asker alone until they share it). A contact's
     *  channel: `agents_answer`,
     *  `hand_back_after_hours`, `status`, `assignee` (`me` or a user id). */
    update(podId, channelId, body) {
      return this.client.request(() => ChannelsService.channelUpdate(podId, channelId, body));
    }
    /** Whether a contact's agent answers them. Off, only members do; on hands
     *  them back to the agent at once (nobody is assigned). */
    setAgentAnswers(podId, channelId, on, options = {}) {
      return this.update(podId, channelId, {
        agents_answer: on,
        ...options.handBackAfterHours !== void 0 ? { hand_back_after_hours: options.handBackAfterHours } : {}
      });
    }
    /** Delete a group made in Lemma and its timeline. A channel an outside place
     *  feeds is archived instead. */
    delete(podId, channelId) {
      return this.client.request(() => ChannelsService.channelDelete(podId, channelId));
    }
    // -- members ----------------------------------------------------------------
    /** Add members of the pod (user ids) and the pod's agents to a group. */
    addMembers(podId, channelId, body) {
      return this.client.request(
        () => {
          var _a2;
          return ChannelsService.channelMemberAdd(podId, channelId, {
            people: (_a2 = body.people) != null ? _a2 : [],
            agents: seats(body.agents)
          });
        }
      );
    }
    /** A person's role in a group, or when an agent in it answers. */
    updateMember(podId, channelId, kind, memberId, body) {
      return this.client.request(
        () => ChannelsService.channelMemberUpdate(podId, channelId, kind, memberId, body)
      );
    }
    /** Take somebody out of a group -- its owners' or an admin's. */
    removeMember(podId, channelId, kind, memberId) {
      return this.client.request(
        () => ChannelsService.channelMemberRemove(podId, channelId, kind, memberId)
      );
    }
    /** Leave a channel the caller is in. */
    leave(podId, channelId) {
      return this.client.request(() => ChannelsService.channelMemberLeave(podId, channelId));
    }
    /** Join a channel the caller may see: a public group, or -- holding
     *  `contact.read` -- a contact's channel. */
    join(podId, channelId) {
      return this.client.request(() => ChannelsService.channelMemberJoin(podId, channelId));
    }
    /** How the caller hears of this channel's lines outside the app: `notify`,
     *  `notify_via` (`null`: the pod's rule), `muted_until` (`null` unmutes). */
    updateMyMembership(podId, channelId, body) {
      return this.client.request(
        () => ChannelsService.channelMemberMeUpdate(podId, channelId, body)
      );
    }
    /** The caller has seen the channel's timeline up to line `seq` -- or, with
     *  `threadRootId`, that thread: a mention is read where it was said. It never
     *  goes back, and never past the newest line. */
    markRead(podId, channelId, seq, threadRootId) {
      const body = { seq, ...threadRootId ? { thread_root_id: threadRootId } : {} };
      return this.client.request(() => ChannelsService.channelRead(podId, channelId, body));
    }
    // -- lines ------------------------------------------------------------------
    /** The timeline, oldest first: the newest page, the page before `beforeSeq`,
     *  or the page after `afterSeq`. A thread's replies are left out and counted
     *  on its first line. */
    messages(podId, channelId, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return ChannelsService.channelMessageList(
            podId,
            channelId,
            options.beforeSeq,
            options.afterSeq,
            (_a2 = options.limit) != null ? _a2 : 50
          );
        }
      );
    }
    /** A thread: its first line, and its replies oldest first after `afterSeq`. */
    thread(podId, channelId, messageId, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return ChannelsService.channelMessageThread(
            podId,
            channelId,
            messageId,
            options.afterSeq,
            (_a2 = options.limit) != null ? _a2 : 50
          );
        }
      );
    }
    /** Write in a channel. A reply goes where its thread is; otherwise to
     *  `source_id`, or the place the channel last heard from -- unless
     *  `members_only` makes it a note to members. Who it names is read from its
     *  mention parts; a named agent answers. The same `client_message_id` is the
     *  same line. */
    post(podId, channelId, body, options = {}) {
      return this.client.request(
        () => ChannelsService.channelMessagePost(podId, channelId, body, options.idempotencyKey)
      );
    }
    /** Change what one of the caller's own lines says: absent is unchanged,
     *  `parts: null` clears them. Parts sent replace the line's parts, and
     *  name whoever their mentions name, as a post does. */
    edit(podId, channelId, messageId, body) {
      const edit = typeof body === "string" ? { text: body } : body;
      return this.client.request(
        () => (
          // The generated type flattens `parts` to `null`: the API takes a list.
          ChannelsService.channelMessageUpdate(podId, channelId, messageId, edit)
        )
      );
    }
    /** Delete one of the caller's own lines; it keeps its place, empty. */
    deleteMessage(podId, channelId, messageId) {
      return this.client.request(
        () => ChannelsService.channelMessageDelete(podId, channelId, messageId)
      );
    }
    /** Answer what a line asks the caller: `{choice}` or `{text}` for a
     *  question, `{decision}` for an approval, a form's fields. */
    answer(podId, channelId, messageId, answer) {
      return this.client.request(
        () => ChannelsService.channelMessageAnswer(podId, channelId, messageId, { answer })
      );
    }
    /** Share an agent's answer made with the caller's own access with
     *  everybody in the channel (`can_share` on the line). Until then only the
     *  caller reads it; sharing it again changes nothing. */
    share(podId, channelId, messageId) {
      return this.client.request(
        () => ChannelsService.channelMessageShare(podId, channelId, messageId)
      );
    }
    /** Where a line went outside Lemma, and what became of each send. */
    deliveries(podId, channelId, messageId) {
      return this.client.request(
        () => ChannelsService.channelDeliveryList(podId, channelId, messageId)
      );
    }
    /** A file a line shares (a `file` part's `file_id`), read as the line's
     *  writer reads it: the bytes, as a `Blob` of the file's content type. */
    file(podId, channelId, messageId, fileId) {
      const [pod, channel, message, file] = [podId, channelId, messageId, fileId].map(encodeURIComponent);
      return this.http.requestBytes("GET", `/pods/${pod}/channels/${channel}/messages/${message}/files/${file}`);
    }
    /** Try a failed or given-up send again, now. */
    retryDelivery(podId, channelId, messageId, deliveryId) {
      return this.client.request(
        () => ChannelsService.channelDeliveryRetry(podId, channelId, messageId, deliveryId)
      );
    }
    // -- across the pod ---------------------------------------------------------
    /** What is new for the caller across the pod: the badges, the questions
     *  waiting on them, and the unread lines naming them. */
    inbox(podId) {
      return this.client.request(() => ChannelsService.channelInboxGet(podId));
    }
    /** Lines matching every word, newest first, in the channels the caller sees
     *  -- or in one of them -- each with its `rank` and a plain-text `snippet`.
     *  `sender` keeps lines one member, contact or agent said; `since`/`until`
     *  (ISO times) bound when; `archived` searches archived channels too. Page
     *  with `next_cursor`. */
    search(podId, q, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b, _c, _d;
          return ChannelsService.channelSearch(
            podId,
            q,
            options.channelId,
            options.kind,
            (_a2 = options.sender) == null ? void 0 : _a2.kind,
            (_b = options.sender) == null ? void 0 : _b.id,
            options.since,
            options.until,
            (_c = options.archived) != null ? _c : false,
            options.cursor,
            (_d = options.limit) != null ? _d : 30
          );
        }
      );
    }
    /** Tell the person this runs as something, in their own channel: a
     *  function's note to whoever it runs for, or a note to yourself. It names
     *  no recipient. A function or agent needs `channel.notify_self` granted on
     *  the pod (`resource_type` `pod`, `resource_name` `/`). */
    notifyMe(podId, text, options = {}) {
      return this.client.request(
        () => AgentSurfacesService.agentNoticeSendSelf(podId, { text }, options.idempotencyKey)
      );
    }
    /** Tell another member of the pod something: a line in their own channel.
     *  `to` is a pod member id, user id or email address. */
    notify(podId, body, options = {}) {
      return this.client.request(
        () => AgentSurfacesService.agentNoticeSend(
          podId,
          body.to,
          { text: body.text },
          options.idempotencyKey
        )
      );
    }
  };

  // src/openapi_client/services/ContactOutreachService.ts
  var ContactOutreachService = class {
    /**
     * Send Outreach
     * Write to a contact first, on one of their handles: email any time,
     * WhatsApp within 24 hours of their last message there. The line goes in
     * their channel, at that handle's place -- opened if new -- and is sent from
     * there. The same `client_message_id`, or `Idempotency-Key`, from the same
     * member is the same line: a retry sends nothing new.
     * @param podId
     * @param contactId
     * @param requestBody
     * @param idempotencyKey
     * @returns OutreachResponse Successful Response
     * @throws ApiError
     */
    static contactOutreachSend(podId, contactId, requestBody, idempotencyKey) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/contacts/{contact_id}/outreach",
        path: {
          "pod_id": podId,
          "contact_id": contactId
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          404: `No such contact.`,
          409: `They asked not to be written to there, or the pod has nowhere to write from.`,
          422: `Not one of their handles, or not one that may be written to first now.`
        }
      });
    }
  };

  // src/openapi_client/services/ContactsService.ts
  var ContactsService = class {
    /**
     * List Contacts
     * The pod's contacts, newest first. Follow `next_cursor` until it is
     * absent.
     * @param podId
     * @param limit
     * @param cursor
     * @param q Only contacts whose name, email address or number holds this.
     * @returns ContactListResponse Successful Response
     * @throws ApiError
     */
    static contactList(podId, limit = 50, cursor, q) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/contacts",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "cursor": cursor,
          "q": q
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Contact
     * Forget a contact: their rows, handles, conversations and chat sessions.
     *
     * See ``services/forget`` for the order, which is what makes a failure safe
     * to retry.
     * @param podId
     * @param contactId
     * @returns void
     * @throws ApiError
     */
    static contactDelete(podId, contactId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/contacts/{contact_id}",
        path: {
          "pod_id": podId,
          "contact_id": contactId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Contact
     * @param podId
     * @param contactId
     * @returns ContactResponse Successful Response
     * @throws ApiError
     */
    static contactGet(podId, contactId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/contacts/{contact_id}",
        path: {
          "pod_id": podId,
          "contact_id": contactId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Contact
     * Rename a contact, or stop the pod's agents answering them (`blocked`).
     * @param podId
     * @param contactId
     * @param requestBody
     * @returns ContactResponse Successful Response
     * @throws ApiError
     */
    static contactUpdate(podId, contactId, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/contacts/{contact_id}",
        path: {
          "pod_id": podId,
          "contact_id": contactId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Export Contact
     * A contact's handles, what was said with them, and the rows that are theirs.
     *
     * Takes a pod admin, as forgetting does: both answer the person the data is
     * about, not the member reading it.
     * @param podId
     * @param contactId
     * @param cursor
     * @returns ContactExportResponse Successful Response
     * @throws ApiError
     */
    static contactExport(podId, contactId, cursor) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/contacts/{contact_id}/export",
        path: {
          "pod_id": podId,
          "contact_id": contactId
        },
        query: {
          "cursor": cursor
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/openapi_client/services/UsageService.ts
  var UsageService = class {
    /**
     * My Events
     * @param organizationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param agentRunId
     * @param conversationId
     * @returns UsageListResponse Successful Response
     * @throws ApiError
     */
    static usageMeEventsList(organizationId, start, end, days = 30, limit = 50, agentRunId, conversationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/me/events",
        query: {
          "organization_id": organizationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "agent_run_id": agentRunId,
          "conversation_id": conversationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * My Limits
     * @param organizationId
     * @returns MyUsageLimitsResponse Successful Response
     * @throws ApiError
     */
    static usageMeLimitsGet(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/me/limits",
        query: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * My Stats
     * @param organizationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param agentRunId
     * @param conversationId
     * @returns UsageStatsResponse Successful Response
     * @throws ApiError
     */
    static usageMeStatsGet(organizationId, start, end, days = 30, limit = 50, agentRunId, conversationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/me/stats",
        query: {
          "organization_id": organizationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "agent_run_id": agentRunId,
          "conversation_id": conversationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * My Summary
     * @param organizationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param agentRunId
     * @param conversationId
     * @returns UsageSummaryResponse Successful Response
     * @throws ApiError
     */
    static usageMeSummaryGet(organizationId, start, end, days = 30, limit = 50, agentRunId, conversationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/me/summary",
        query: {
          "organization_id": organizationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "agent_run_id": agentRunId,
          "conversation_id": conversationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Contacts Cap
     * The organization's cap on what answering contacts may cost a month.
     * @param organizationId
     * @returns ContactsCapResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationContactsCapGet(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/organizations/{organization_id}/contacts-cap",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Contacts Cap
     * Set the cap, or remove it for no limit. Organization owners only.
     *
     * Contacts are never billed, so this is the ceiling on what people outside
     * the organization can cost it: past it, its bots stop answering them until
     * the month turns, and hand their conversations to members. Billing is an
     * owner's, and so is this.
     * @param organizationId
     * @param requestBody
     * @returns ContactsCapResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationContactsCapUpdate(organizationId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/usage/organizations/{organization_id}/contacts-cap",
        path: {
          "organization_id": organizationId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Usage Events
     * @param organizationId
     * @param agentRunId
     * @param conversationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param podId
     * @param userId
     * @param agentId
     * @param profileId
     * @param profileScope
     * @param modelName
     * @param usageKind
     * @param sourceType
     * @param status
     * @returns UsageListResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationEventsList(organizationId, agentRunId, conversationId, start, end, days = 30, limit = 100, podId, userId, agentId, profileId, profileScope, modelName, usageKind, sourceType, status) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/organizations/{organization_id}/events",
        path: {
          "organization_id": organizationId
        },
        query: {
          "agent_run_id": agentRunId,
          "conversation_id": conversationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "pod_id": podId,
          "user_id": userId,
          "agent_id": agentId,
          "profile_id": profileId,
          "profile_scope": profileScope,
          "model_name": modelName,
          "usage_kind": usageKind,
          "source_type": sourceType,
          "status": status
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Usage Limits
     * @param organizationId
     * @returns UsageLimitsResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationLimitsGet(organizationId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/organizations/{organization_id}/limits",
        path: {
          "organization_id": organizationId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get My Usage
     * @param organizationId
     * @param agentRunId
     * @param conversationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param podId
     * @param userId
     * @param agentId
     * @param profileId
     * @param profileScope
     * @param modelName
     * @param usageKind
     * @param sourceType
     * @param status
     * @returns UsageSummaryResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationMeSummaryGet(organizationId, agentRunId, conversationId, start, end, days = 30, limit = 100, podId, userId, agentId, profileId, profileScope, modelName, usageKind, sourceType, status) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/organizations/{organization_id}/me",
        path: {
          "organization_id": organizationId
        },
        query: {
          "agent_run_id": agentRunId,
          "conversation_id": conversationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "pod_id": podId,
          "user_id": userId,
          "agent_id": agentId,
          "profile_id": profileId,
          "profile_scope": profileScope,
          "model_name": modelName,
          "usage_kind": usageKind,
          "source_type": sourceType,
          "status": status
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Usage Stats
     * @param organizationId
     * @param agentRunId
     * @param conversationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param podId
     * @param userId
     * @param agentId
     * @param profileId
     * @param profileScope
     * @param modelName
     * @param usageKind
     * @param sourceType
     * @param status
     * @param granularity
     * @param groupBy
     * @returns UsageStatsResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationStatsGet(organizationId, agentRunId, conversationId, start, end, days = 30, limit = 100, podId, userId, agentId, profileId, profileScope, modelName, usageKind, sourceType, status, granularity = "day", groupBy) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/organizations/{organization_id}/stats",
        path: {
          "organization_id": organizationId
        },
        query: {
          "agent_run_id": agentRunId,
          "conversation_id": conversationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "pod_id": podId,
          "user_id": userId,
          "agent_id": agentId,
          "profile_id": profileId,
          "profile_scope": profileScope,
          "model_name": modelName,
          "usage_kind": usageKind,
          "source_type": sourceType,
          "status": status,
          "granularity": granularity,
          "group_by": groupBy
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Organization Usage Summary
     * @param organizationId
     * @param agentRunId
     * @param conversationId
     * @param start
     * @param end
     * @param days
     * @param limit
     * @param podId
     * @param userId
     * @param agentId
     * @param profileId
     * @param profileScope
     * @param modelName
     * @param usageKind
     * @param sourceType
     * @param status
     * @returns UsageSummaryResponse Successful Response
     * @throws ApiError
     */
    static usageOrganizationSummaryGet(organizationId, agentRunId, conversationId, start, end, days = 30, limit = 100, podId, userId, agentId, profileId, profileScope, modelName, usageKind, sourceType, status) {
      return request(OpenAPI, {
        method: "GET",
        url: "/usage/organizations/{organization_id}/summary",
        path: {
          "organization_id": organizationId
        },
        query: {
          "agent_run_id": agentRunId,
          "conversation_id": conversationId,
          "start": start,
          "end": end,
          "days": days,
          "limit": limit,
          "pod_id": podId,
          "user_id": userId,
          "agent_id": agentId,
          "profile_id": profileId,
          "profile_scope": profileScope,
          "model_name": modelName,
          "usage_kind": usageKind,
          "source_type": sourceType,
          "status": status
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/contacts.ts
  var ContactsNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
      /**
       * Web widgets: the pod's chat on other people's pages, and the key a form page adds rows with. The public key
       * goes in the page and names the widget only; the signing secret, returned by
       * `create` and `reissue` once, stays on the customer's server.
       */
      __publicField(this, "widgets", {
        list: (podId) => this.client.request(() => AgentSurfacesService.agentWebWidgetList(podId)),
        create: (podId, payload) => this.client.request(() => AgentSurfacesService.agentWebWidgetCreate(podId, payload)),
        update: (podId, widgetId, payload) => this.client.request(
          () => AgentSurfacesService.agentWebWidgetUpdate(podId, widgetId, payload)
        ),
        reissue: (podId, widgetId) => this.client.request(
          () => AgentSurfacesService.agentWebWidgetReissue(podId, widgetId)
        ),
        remove: (podId, widgetId) => this.client.request(() => AgentSurfacesService.agentWebWidgetDelete(podId, widgetId))
      });
    }
    /** The pod's contacts, newest first. Pass the opaque `next_cursor` back as
     *  `cursor` for the next page. */
    list(podId, options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return ContactsService.contactList(podId, (_a2 = options.limit) != null ? _a2 : 50, options.cursor);
        }
      );
    }
    /** One contact, with the handles they are known by. */
    get(podId, contactId) {
      return this.client.request(() => ContactsService.contactGet(podId, contactId));
    }
    /** Change the name a contact is addressed by. */
    rename(podId, contactId, displayName) {
      return this.client.request(
        () => ContactsService.contactUpdate(podId, contactId, { display_name: displayName })
      );
    }
    /** Write to a contact first, on one of their handles: email any time,
     *  WhatsApp within 24 hours of their last message there, never a handle that
     *  asked the pod to stop. Returns the line, in their channel at that handle's
     *  place (opened if new), and its delivery -- `PENDING` until it goes. */
    outreach(podId, contactId, payload, options = {}) {
      return this.client.request(
        () => ContactOutreachService.contactOutreachSend(podId, contactId, payload, options.idempotencyKey)
      );
    }
    /** One page of everything the pod holds about a contact: handles,
     *  conversations, then rows. Pass `next_cursor` back as `cursor` until absent. */
    export(podId, contactId, options = {}) {
      return this.client.request(
        () => ContactsService.contactExport(podId, contactId, options.cursor)
      );
    }
    /** Forget a contact: their rows, handles, conversations and chat sessions. */
    remove(podId, contactId) {
      return this.client.request(() => ContactsService.contactDelete(podId, contactId));
    }
    /** The organization's monthly cap on answering contacts, and this month's spend. */
    cap(organizationId) {
      return this.client.request(
        () => UsageService.usageOrganizationContactsCapGet(organizationId)
      );
    }
    /** Set the cap in USD, or `null` for no limit. Takes an organization owner. */
    setCap(organizationId, monthlyLimitUsd) {
      return this.client.request(
        () => UsageService.usageOrganizationContactsCapUpdate(organizationId, {
          monthly_limit_usd: monthlyLimitUsd
        })
      );
    }
  };

  // src/openapi_client/services/AgentSurfacesMeService.ts
  var AgentSurfacesMeService = class {
    /**
     * List My Surfaces
     * Every surface across the current user's pods, grouped by platform, with
     * the chosen default and a ``conflict`` flag when two of them answer at the
     * same address.
     * @returns UserSurfacesResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceListMine() {
      return request(OpenAPI, {
        method: "GET",
        url: "/surfaces/me"
      });
    }
    /**
     * Set My Default Surface
     * Choose which surface answers the current user for a platform when several
     * could (e.g. a shared system bot spanning pods in different orgs).
     * @param requestBody
     * @returns UserSurfacesResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceSetMyDefault(requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/surfaces/me/default",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List My Telegram Accounts
     * The Telegram accounts the current user proved from a Lemma session, still
     * theirs: every bot knows them as this user.
     * @returns TelegramAccountsResponse Successful Response
     * @throws ApiError
     */
    static agentSurfaceListMyTelegramAccounts() {
      return request(OpenAPI, {
        method: "GET",
        url: "/surfaces/me/telegram-accounts"
      });
    }
    /**
     * Unlink My Telegram Account
     * Unlink one of them: from its next message the account is a stranger's.
     * @param accountId
     * @returns void
     * @throws ApiError
     */
    static agentSurfaceUnlinkMyTelegramAccount(accountId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/surfaces/me/telegram-accounts/{account_id}",
        path: {
          "account_id": accountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/user-surfaces.ts
  var UserSurfacesNamespace = class {
    constructor(client) {
      __publicField(this, "client", client);
    }
    /** List my surfaces across all pods, grouped by platform. */
    list() {
      return this.client.request(() => AgentSurfacesMeService.agentSurfaceListMine());
    }
    /** Choose which surface answers me on a platform when several could. */
    setDefault(payload) {
      return this.client.request(
        () => AgentSurfacesMeService.agentSurfaceSetMyDefault(payload)
      );
    }
    /** The Telegram accounts I proved from a Lemma session; every bot knows them as me. */
    telegramAccounts() {
      return this.client.request(
        () => AgentSurfacesMeService.agentSurfaceListMyTelegramAccounts()
      );
    }
    /** Unlink one of them: from its next message it is a stranger's. */
    unlinkTelegramAccount(accountId) {
      return this.client.request(
        () => AgentSurfacesMeService.agentSurfaceUnlinkMyTelegramAccount(accountId)
      );
    }
  };

  // src/openapi_client/services/RecordsService.ts
  var RecordsService = class {
    /**
     * List Records
     * List table records with token pagination only. Use the datastore query endpoint for joins, aggregates, or custom read-only SQL.
     * @param podId
     * @param tableName
     * @param limit Max number of rows to return, up to 1000. Page beyond that with `page_token`.
     * @param offset Row offset for direct pagination.
     * @param filter Optional repeated JSON filters for advanced comparisons. Each `filter` value must be a JSON object with shape `{"field":"<column_name>","op":"<operator>","value":<comparison_value>}`. Allowed operators are: `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `like`, `ilike`, `in`. `in` takes an array `value` and matches any of its members; an empty array matches nothing. `like` and `ilike` take a SQL pattern, where `%` matches any run of characters and `_` matches exactly one — to match either literally, escape it with a backslash (`price\_usd`). Repeat the query parameter to combine multiple filters with AND semantics. Examples: `filter={"field":"amount","op":"gt","value":100}`, `filter={"field":"status","op":"in","value":["OPEN","PENDING"]}`.
     * @param sort Optional repeated JSON sort clauses. Each `sort` value must be a JSON object with shape `{"field":"<column_name>","direction":"<direction>"}`. Allowed directions are: `asc`, `desc`. Repeat the query parameter to provide multi-column sorting in priority order. Example: `sort={"field":"created_at","direction":"desc"}`.
     * @param pageToken Opaque token from a previous response page.
     * @param mode Row-visibility mode for RLS-enabled tables. Omitted/`USER` (default) scopes rows to the signed-in user's own records — the per-user semantics an app app expects. `ADMIN` returns/operates on every member's rows and requires permission to administer the table; a caller without it gets a 403. Ignored for non-RLS tables, whose rows are shared by all members.
     * @returns RecordListResponse Successful Response
     * @throws ApiError
     */
    static recordList(podId, tableName, limit = 20, offset, filter, sort, pageToken, mode) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        query: {
          "limit": limit,
          "offset": offset,
          "filter": filter,
          "sort": sort,
          "page_token": pageToken,
          "mode": mode
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Record
     * Insert a record into a table. Returns the created record object keyed by column name (no envelope). Reserved tables (`reserved_*`) are system-managed and cannot be mutated through record write endpoints.
     * @param podId
     * @param tableName
     * @param requestBody
     * @returns any Successful Response
     * @throws ApiError
     */
    static recordCreate(podId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Bulk Create
     * Insert multiple records in one request. Returns the affected-row count.
     * @param podId
     * @param tableName
     * @param requestBody
     * @returns DatastoreCountResponse Successful Response
     * @throws ApiError
     */
    static recordBulkCreate(podId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/bulk/create",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Bulk Delete
     * Delete multiple records by primary key values. Returns the affected-row count.
     * @param podId
     * @param tableName
     * @param requestBody
     * @param mode Row-visibility mode for RLS-enabled tables. Omitted/`USER` (default) scopes rows to the signed-in user's own records — the per-user semantics an app app expects. `ADMIN` returns/operates on every member's rows and requires permission to administer the table; a caller without it gets a 403. Ignored for non-RLS tables, whose rows are shared by all members.
     * @returns DatastoreCountResponse Successful Response
     * @throws ApiError
     */
    static recordBulkDelete(podId, tableName, requestBody, mode) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/bulk/delete",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        query: {
          "mode": mode
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Bulk Update
     * Update multiple records in one request (each item needs primary key). Returns the affected-row count.
     * @param podId
     * @param tableName
     * @param requestBody
     * @param mode Row-visibility mode for RLS-enabled tables. Omitted/`USER` (default) scopes rows to the signed-in user's own records — the per-user semantics an app app expects. `ADMIN` returns/operates on every member's rows and requires permission to administer the table; a caller without it gets a 403. Ignored for non-RLS tables, whose rows are shared by all members.
     * @returns DatastoreCountResponse Successful Response
     * @throws ApiError
     */
    static recordBulkUpdate(podId, tableName, requestBody, mode) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/bulk/update",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        query: {
          "mode": mode
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Record
     * Delete a record by primary key.
     * @param podId
     * @param tableName
     * @param recordId
     * @param mode Row-visibility mode for RLS-enabled tables. Omitted/`USER` (default) scopes rows to the signed-in user's own records — the per-user semantics an app app expects. `ADMIN` returns/operates on every member's rows and requires permission to administer the table; a caller without it gets a 403. Ignored for non-RLS tables, whose rows are shared by all members.
     * @returns void
     * @throws ApiError
     */
    static recordDelete(podId, tableName, recordId, mode) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}",
        path: {
          "pod_id": podId,
          "table_name": tableName,
          "record_id": recordId
        },
        query: {
          "mode": mode
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Record
     * Fetch one record by primary key value (returns the record object, no envelope). The `record_id` path segment is the table's primary key value as stored in the table, not necessarily a UUID.
     * @param podId
     * @param tableName
     * @param recordId
     * @param mode Row-visibility mode for RLS-enabled tables. Omitted/`USER` (default) scopes rows to the signed-in user's own records — the per-user semantics an app app expects. `ADMIN` returns/operates on every member's rows and requires permission to administer the table; a caller without it gets a 403. Ignored for non-RLS tables, whose rows are shared by all members.
     * @returns any Successful Response
     * @throws ApiError
     */
    static recordGet(podId, tableName, recordId, mode) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}",
        path: {
          "pod_id": podId,
          "table_name": tableName,
          "record_id": recordId
        },
        query: {
          "mode": mode
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Record
     * Patch a record by primary key. Returns the updated record object (no envelope). Pass `expected_updated_at` to make the patch conditional on the row not having changed since it was read; the request then answers 409 rather than overwriting another client's edit.
     * @param podId
     * @param tableName
     * @param recordId
     * @param requestBody
     * @param mode Row-visibility mode for RLS-enabled tables. Omitted/`USER` (default) scopes rows to the signed-in user's own records — the per-user semantics an app app expects. `ADMIN` returns/operates on every member's rows and requires permission to administer the table; a caller without it gets a 403. Ignored for non-RLS tables, whose rows are shared by all members.
     * @returns any Successful Response
     * @throws ApiError
     */
    static recordUpdate(podId, tableName, recordId, requestBody, mode) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}",
        path: {
          "pod_id": podId,
          "table_name": tableName,
          "record_id": recordId
        },
        query: {
          "mode": mode
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Hand On or Claim a Record
     * Make a row another member's, or claim one nobody owns. The table's row rules decide who may: a role with `reassign` hands on rows it may change, one with `unassigned` claims unowned rows. A row you may not hand on reads as not found.
     * @param podId
     * @param tableName
     * @param recordId
     * @param requestBody
     * @returns any Successful Response
     * @throws ApiError
     */
    static recordOwnerSet(podId, tableName, recordId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/records/{record_id}/owner",
        path: {
          "pod_id": podId,
          "table_name": tableName,
          "record_id": recordId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/records.ts
  function serializeFilters(filters) {
    if (!filters || filters.length === 0) {
      return void 0;
    }
    return filters.map((filter) => JSON.stringify(filter));
  }
  function serializeSort(sort) {
    if (!sort || sort.length === 0) {
      return void 0;
    }
    return sort.map((entry) => JSON.stringify(entry));
  }
  var RecordsNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
      __publicField(this, "bulk", {
        // `upsert` is what makes a bulk create idempotent: rows that conflict on
        // the table's primary key are updated rather than failing the request,
        // which is what re-seeding needs. The endpoint and the Python SDK have
        // always accepted it; only this wrapper dropped it.
        create: (table, records, options = {}) => {
          var _a2;
          const payload = { records, upsert: (_a2 = options.upsert) != null ? _a2 : false };
          return this.client.request(() => RecordsService.recordBulkCreate(this.podId(), table, payload));
        },
        update: (table, records) => {
          const payload = { records };
          return this.client.request(() => RecordsService.recordBulkUpdate(this.podId(), table, payload));
        },
        delete: (table, recordIds) => {
          const payload = { record_ids: recordIds };
          return this.client.request(() => RecordsService.recordBulkDelete(this.podId(), table, payload));
        }
      });
    }
    /**
     * One page of a table's rows. `limit` defaults to 20 and the rest is behind
     * `next_page_token`; see {@link listAll} when the answer has to be complete.
     */
    list(table, options = {}) {
      const { filters, sort, limit, pageToken, offset } = options;
      return this.client.request(
        () => RecordsService.recordList(
          this.podId(),
          table,
          limit != null ? limit : 20,
          offset,
          serializeFilters(filters),
          serializeSort(sort),
          pageToken
        )
      );
    }
    /**
     * Every matching row, paged to exhaustion.
     *
     * "Read a table" and "read all of a table" are different operations and the
     * difference is invisible at the call site, so a default page of 20 makes a
     * partial read look complete. The filter and sort are re-sent with every
     * page, so the walk cannot widen halfway through.
     */
    async listAll(table, options = {}) {
      var _a2, _b;
      const { filters, sort, offset, pageSize } = options;
      const rows = [];
      let pageToken;
      const seen = /* @__PURE__ */ new Set();
      for (; ; ) {
        const page = await this.list(table, {
          filters,
          sort,
          offset,
          limit: pageSize != null ? pageSize : 500,
          pageToken
        });
        rows.push(...(_a2 = page.items) != null ? _a2 : []);
        pageToken = (_b = page.next_page_token) != null ? _b : void 0;
        if (!pageToken) {
          return rows;
        }
        if (seen.has(pageToken)) {
          throw new Error(`Record pages for table "${table}" repeated page token "${pageToken}"; stopping.`);
        }
        seen.add(pageToken);
      }
    }
    create(table, data) {
      return this.client.request(() => RecordsService.recordCreate(this.podId(), table, { data }));
    }
    get(table, recordId) {
      return this.client.request(() => RecordsService.recordGet(this.podId(), table, recordId));
    }
    update(table, recordId, data) {
      return this.client.request(() => RecordsService.recordUpdate(this.podId(), table, recordId, { data }));
    }
    delete(table, recordId) {
      return this.client.request(() => RecordsService.recordDelete(this.podId(), table, recordId));
    }
    /** Hand a row to another member, or claim an unowned one (your own id). The
     * table's row rules decide who may. */
    setOwner(table, recordId, userId) {
      return this.client.request(() => RecordsService.recordOwnerSet(this.podId(), table, recordId, { user_id: userId }));
    }
    query(table, payload) {
      return this.client.request(() => {
        var _a2;
        return RecordsService.recordList(
          this.podId(),
          table,
          (_a2 = payload.limit) != null ? _a2 : 20,
          payload.offset,
          serializeFilters(payload.filters),
          serializeSort(payload.sort),
          payload.page_token
        );
      });
    }
  };

  // src/openapi_client/services/PodResourceAccessService.ts
  var PodResourceAccessService = class {
    /**
     * Get Resource Access
     * @param podId
     * @param resourceType
     * @param resourceName
     * @returns ResourceAccessResponse Successful Response
     * @throws ApiError
     */
    static podResourceAccessGet(podId, resourceType, resourceName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/resources/{resource_type}/{resource_name}/access",
        path: {
          "pod_id": podId,
          "resource_type": resourceType,
          "resource_name": resourceName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Resource Access Grant
     * @param podId
     * @param resourceType
     * @param resourceName
     * @param granteeType
     * @param granteeId
     * @returns ResourceAccessResponse Successful Response
     * @throws ApiError
     */
    static podResourceAccessGrantDelete(podId, resourceType, resourceName, granteeType, granteeId) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/resources/{resource_type}/{resource_name}/access/grantees/{grantee_type}/{grantee_id}",
        path: {
          "pod_id": podId,
          "resource_type": resourceType,
          "resource_name": resourceName,
          "grantee_type": granteeType,
          "grantee_id": granteeId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Replace Resource Access Grant
     * @param podId
     * @param resourceType
     * @param resourceName
     * @param granteeType
     * @param granteeId
     * @param requestBody
     * @returns ResourceAccessResponse Successful Response
     * @throws ApiError
     */
    static podResourceAccessGrantReplace(podId, resourceType, resourceName, granteeType, granteeId, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/resources/{resource_type}/{resource_name}/access/grantees/{grantee_type}/{grantee_id}",
        path: {
          "pod_id": podId,
          "resource_type": resourceType,
          "resource_name": resourceName,
          "grantee_type": granteeType,
          "grantee_id": granteeId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/openapi_client/services/PodResourcePreviewService.ts
  var PodResourcePreviewService = class {
    /**
     * Preview a Shared Resource
     * Describe a shared resource, addressed by id or by name.
     *
     * Both, because the two live in different worlds: agents, apps and tables are
     * linked by name, while a document's "name" is its stored path — which a
     * recipient does not have, since the link they were sent carries an id
     * precisely so it does not depend on a path.
     * @param podId
     * @param resourceType
     * @param name
     * @param id
     * @returns ResourcePreviewResponse Successful Response
     * @throws ApiError
     */
    static podResourcePreview(podId, resourceType, name, id) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/resources/{resource_type}/preview",
        path: {
          "pod_id": podId,
          "resource_type": resourceType
        },
        query: {
          "name": name,
          "id": id
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/resource-access.ts
  var ResourceAccessNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
    }
    /**
     * Ask whether a shared resource is readable, and what it is.
     *
     * The one call here that does not need pod membership — it is what a link
     * recipient asks before anything is rendered. Rejects with 404 both when the
     * resource does not exist and when it is not theirs to see, so it cannot be
     * used to discover what a pod contains.
     */
    preview(resourceType, target, podId) {
      return this.client.request(
        () => PodResourcePreviewService.podResourcePreview(
          podId != null ? podId : this.podId(),
          resourceType,
          target.name,
          target.id
        )
      );
    }
    get(resourceType, resourceName, podId) {
      return this.client.request(
        () => PodResourceAccessService.podResourceAccessGet(podId != null ? podId : this.podId(), resourceType, resourceName)
      );
    }
    replaceGrant(resourceType, resourceName, granteeType, granteeId, payload, podId) {
      return this.client.request(
        () => PodResourceAccessService.podResourceAccessGrantReplace(
          podId != null ? podId : this.podId(),
          resourceType,
          resourceName,
          granteeType,
          granteeId,
          payload
        )
      );
    }
    deleteGrant(resourceType, resourceName, granteeType, granteeId, podId) {
      return this.client.request(
        () => PodResourceAccessService.podResourceAccessGrantDelete(
          podId != null ? podId : this.podId(),
          resourceType,
          resourceName,
          granteeType,
          granteeId
        )
      );
    }
  };

  // src/openapi_client/services/CallsService.ts
  var CallsService = class {
    /**
     * Open a call
     * Open a live voice call with a pod agent, in the chat named by `conversation_id` or in a new conversation. The call is held in that conversation: its agent coordinates the call, hands work to sub-agents and shows things on the call's canvas. Connect to `/pods/{pod_id}/calls/{call_id}/socket` to talk.
     * @param podId
     * @param requestBody
     * @returns CallResponse Successful Response
     * @throws ApiError
     */
    static callOpen(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/calls",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          403: `The caller may not run this agent.`,
          404: `The agent, or the conversation, was not found.`,
          409: `That conversation cannot hold a call.`,
          422: `The caller cannot run the model the agent runs on.`,
          503: `No voice engine is configured.`
        }
      });
    }
    /**
     * Call configuration
     * Which voice engines this server can open a call with.
     * @param podId
     * @returns CallConfigResponse Successful Response
     * @throws ApiError
     */
    static callConfig(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/calls/config",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/calls.ts
  var CallsNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
    }
    /** The voice engines this server can open a call with, the default first. */
    config() {
      return this.client.request(() => CallsService.callConfig(this.podId()));
    }
    /** Open a call with `agent_name`, or the pod's default agent. */
    open(payload = {}) {
      return this.client.request(() => CallsService.callOpen(this.podId(), payload));
    }
  };

  // src/openapi_client/services/DecisionsService.ts
  var DecisionsService = class {
    /**
     * Make a decision
     * Answer closed questions -- a choice, several choices, yes or no, a point on a scale -- about one piece of evidence. Nothing is stored: record the answer wherever it matters to you. Treat an answer of null, or a confidence below your own threshold, as unsure. 422 means the request cannot be asked as sent; 429 and 503 mean ask again later.
     * @param podId
     * @param requestBody
     * @returns DecisionResponse Successful Response
     * @throws ApiError
     */
    static decisionMake(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/decisions",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          413: `The request body is too large.`,
          422: `The questions, evidence or examples are not valid.`,
          429: `Rate or spend limit reached; see Retry-After.`,
          503: `The decision provider did not answer; retry.`
        }
      });
    }
  };

  // src/namespaces/decisions.ts
  var DecisionsNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
    }
    /**
     * Answers come back per question key. Treat one as unsure when `value` is
     * `null`, or `confidence` is set and below your own threshold: the
     * language-model provider answers `null` when the evidence did not support
     * an answer, and the `typesafe` provider always answers the value it judged
     * most likely, with that value's probability as `confidence` where it reports
     * one (for several choices, the confidence of the least certain per-option
     * decision, not the probability of the whole selection). A value whose
     * `confidence` is `null` carries no measure -- every answer of the
     * language-model provider, and a `typesafe` scale read from its score alone
     * -- so it is its own case, neither sure nor unsure, and where it goes is
     * yours to decide. A provider that could not
     * answer rejects instead (503 or 429), so "unsure" and "failed" never look
     * alike.
     */
    make(payload) {
      return this.client.request(
        () => DecisionsService.decisionMake(this.podId(), payload)
      );
    }
  };

  // src/openapi_client/services/SchedulesService.ts
  var SchedulesService = class {
    /**
     * List Events
     * What standing work here can start on: the platform's own events, then
     * every event on an MCP server behind one of the pod's connectors the caller
     * may use. A connected app's catalog triggers are listed per install
     * (`connector.trigger.list`).
     * @param podId
     * @returns EventCatalogResponse Successful Response
     * @throws ApiError
     */
    static scheduleEventList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/events",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Schedules
     * List pod schedules.
     * @param podId
     * @param scheduleType
     * @param isActive
     * @param agentName
     * @param workflowName
     * @param name
     * @param limit
     * @param pageToken
     * @returns ScheduleListResponse Successful Response
     * @throws ApiError
     */
    static scheduleList(podId, scheduleType, isActive, agentName, workflowName, name, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/schedules",
        path: {
          "pod_id": podId
        },
        query: {
          "schedule_type": scheduleType,
          "is_active": isActive,
          "agent_name": agentName,
          "workflow_name": workflowName,
          "name": name,
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Schedule
     * Create a new pod schedule.
     * @param podId
     * @param requestBody
     * @returns ScheduleDetailResponse Successful Response
     * @throws ApiError
     */
    static scheduleCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/schedules",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Schedule
     * Delete a schedule.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns void
     * @throws ApiError
     */
    static scheduleDelete(podId, scheduleName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/schedules/{schedule_name}",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Schedule
     * Get a schedule.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns ScheduleDetailResponse Successful Response
     * @throws ApiError
     */
    static scheduleGet(podId, scheduleName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/schedules/{schedule_name}",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Schedule
     * Update a schedule.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param requestBody
     * @returns ScheduleDetailResponse Successful Response
     * @throws ApiError
     */
    static scheduleUpdate(podId, scheduleName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/schedules/{schedule_name}",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Enrolments
     * Who has a per-member schedule on: everyone, for those who may change
     * it; only yourself, for everyone else.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns EnrolmentListResponse Successful Response
     * @throws ApiError
     */
    static scheduleEnrolmentList(podId, scheduleName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/schedules/{schedule_name}/enrolments",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Turn Off For Me
     * Turn a per-member schedule off for yourself. Others' stay on.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns void
     * @throws ApiError
     */
    static scheduleEnrolmentTurnOff(podId, scheduleName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/schedules/{schedule_name}/enrolments/me",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Turn On For Me
     * Turn a per-member schedule on for yourself: it runs as you, with your
     * accounts, at every fire from now on. One that listens for an event listens
     * on your own account, and is refused until you have connected one.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param podAccountId For one that listens for an event: which of your own accounts in the pod it listens through. Omitted: the one it used before, else your default for its connector. Never somebody else's, nor one shared with the pod.
     * @returns EnrolmentResponse Successful Response
     * @throws ApiError
     */
    static scheduleEnrolmentTurnOn(podId, scheduleName, podAccountId) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/schedules/{schedule_name}/enrolments/me",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        query: {
          "pod_account_id": podAccountId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Schedule Runs
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param limit
     * @param status Only runs that report this status -- the target's outcome once there is one.
     * @param skipped true: only events the schedule's filter skipped. false: leave them out, which is what a busy webhook schedule's history usually needs. Omitted: both.
     * @returns ScheduleRunListResponse Successful Response
     * @throws ApiError
     */
    static scheduleRunList(podId, scheduleName, limit = 100, status, skipped) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/schedules/{schedule_name}/runs",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        query: {
          "limit": limit,
          "status": status,
          "skipped": skipped
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Schedule Run
     * Start one run of a TIME schedule now, outside its timing.
     *
     * Takes no body. The run carries what the schedule's own firing would, is
     * held to the same daily ceiling and `max_concurrent_runs`, and its target
     * is started by the same job, so the run answers `PROCESSING` until it is
     * handed over. It runs as the person asking, who must be able to change the
     * schedule and run its target; its metadata says `manual: true` and who
     * started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
     * has no event to carry, and with 409 while the schedule is paused, has no
     * target, is full, or has reached its daily ceiling.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns ScheduleRunResponse Successful Response
     * @throws ApiError
     */
    static scheduleRunCreate(podId, scheduleName) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/schedules/{schedule_name}/runs",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        errors: {
          404: `No such schedule in this pod.`,
          409: `The schedule is paused, has no target, is full, or has reached its daily ceiling.`,
          422: `A WEBHOOK or DATASTORE schedule, which has no event to carry.`
        }
      });
    }
    /**
     * Retry Schedule Run
     * @param podId
     * @param runId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @returns ScheduleRunResponse Successful Response
     * @throws ApiError
     */
    static scheduleRunRetry(podId, runId, scheduleName) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/schedules/{schedule_name}/runs/{run_id}/retry",
        path: {
          "pod_id": podId,
          "run_id": runId,
          "schedule_name": scheduleName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Schedule Skips
     * What the trigger let pass without firing -- e.g. the changes of a bulk
     * write or an import it is set to skip -- newest first.
     * @param podId
     * @param scheduleName The schedule's name. Its id is accepted too, and is the only way to address one the platform made for itself.
     * @param limit
     * @param pageToken
     * @returns TriggerSkipListResponse Successful Response
     * @throws ApiError
     */
    static scheduleSkipList(podId, scheduleName, limit = 50, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/schedules/{schedule_name}/skips",
        path: {
          "pod_id": podId,
          "schedule_name": scheduleName
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/schedules.ts
  var SchedulesNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
    }
    list(options = {}) {
      return this.client.request(
        () => {
          var _a2;
          return SchedulesService.scheduleList(
            this.podId(),
            options.scheduleType,
            options.isActive,
            options.agentName,
            options.workflowName,
            options.name,
            (_a2 = options.limit) != null ? _a2 : 100,
            options.pageToken
          );
        }
      );
    }
    create(payload) {
      return this.client.request(() => SchedulesService.scheduleCreate(this.podId(), payload));
    }
    /**
     * What a schedule here can start on: the platform's own events, then every
     * event on an MCP server behind one of the pod's connectors the caller may use.
     */
    events() {
      return this.client.request(() => SchedulesService.scheduleEventList(this.podId()));
    }
    get(scheduleId) {
      return this.client.request(() => SchedulesService.scheduleGet(this.podId(), scheduleId));
    }
    update(scheduleId, payload) {
      return this.client.request(() => SchedulesService.scheduleUpdate(this.podId(), scheduleId, payload));
    }
    delete(scheduleId) {
      return this.client.request(() => SchedulesService.scheduleDelete(this.podId(), scheduleId));
    }
    /**
     * A schedule's runs, newest first. `status` keeps runs reporting that status
     * (a target's outcome once it has one); `skipped: true` keeps only events the
     * schedule's filter skipped and `skipped: false` leaves them out.
     */
    runs(scheduleId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return SchedulesService.scheduleRunList(
            this.podId(),
            scheduleId,
            (_a2 = options.limit) != null ? _a2 : 100,
            (_b = options.status) != null ? _b : void 0,
            options.skipped
          );
        }
      );
    }
    /**
     * What a trigger let pass without firing, newest first, aggregated: one item
     * per delivered page and reason (`bulk_write`, `import_write`, `fire_cap`)
     * with its `count`. Pass the response's `next_page_token` back as
     * `pageToken` for the next page.
     */
    skips(scheduleId, options = {}) {
      return this.client.request(
        () => {
          var _a2, _b;
          return SchedulesService.scheduleSkipList(
            this.podId(),
            scheduleId,
            (_a2 = options.limit) != null ? _a2 : 50,
            (_b = options.pageToken) != null ? _b : void 0
          );
        }
      );
    }
    /**
     * Start one run of a TIME schedule now, outside its timing, as the caller;
     * answers the run (`PROCESSING` until its target is handed over). Held to the
     * schedule's daily ceiling and `max_concurrent_runs` like any firing. A
     * WEBHOOK or DATASTORE schedule is refused (422), as is a paused one (409).
     */
    runNow(scheduleId) {
      return this.client.request(
        () => SchedulesService.scheduleRunCreate(this.podId(), scheduleId)
      );
    }
    /** Run a failed or dead-lettered run again with the same event; answers the new run. */
    retryRun(scheduleId, runId) {
      return this.client.request(
        () => SchedulesService.scheduleRunRetry(this.podId(), scheduleId, runId)
      );
    }
    /** Who has a PER_MEMBER schedule on: everyone, if you may change it; otherwise only you. */
    enrolments(scheduleId) {
      return this.client.request(
        () => SchedulesService.scheduleEnrolmentList(this.podId(), scheduleId)
      );
    }
    /**
     * Turn a PER_MEMBER schedule on for yourself: it runs as you, with your
     * accounts, from now on. One that listens for an event listens on your own
     * account: `podAccountId` says which, when you have several.
     */
    turnOnForMe(scheduleId, options = {}) {
      return this.client.request(
        () => SchedulesService.scheduleEnrolmentTurnOn(this.podId(), scheduleId, options.podAccountId)
      );
    }
    /** Turn a PER_MEMBER schedule off for yourself. Others' stay on. */
    turnOffForMe(scheduleId) {
      return this.client.request(
        () => SchedulesService.scheduleEnrolmentTurnOff(this.podId(), scheduleId)
      );
    }
  };

  // src/openapi_client/services/TablesService.ts
  var TablesService = class {
    /**
     * Tables Open To People Outside
     * The open tables of the pod that the caller can read.
     * @param podId
     * @returns OpenTablesResponse Successful Response
     * @throws ApiError
     */
    static tablePublicRowsList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/public-rows",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Tables
     * List tables in a datastore.
     * @param podId
     * @param limit Max number of tables to return.
     * @param pageToken Cursor from a previous response for pagination.
     * @returns TableListResponse Successful Response
     * @throws ApiError
     */
    static tableList(podId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/tables",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Table
     * Create a table in a datastore. Define primary key, column schema, and optional RLS behavior.
     * @param podId
     * @param requestBody
     * @returns TableDetailResponse Successful Response
     * @throws ApiError
     */
    static tableCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Table
     * Delete a table and all records in it.
     * @param podId
     * @param tableName
     * @returns void
     * @throws ApiError
     */
    static tableDelete(podId, tableName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/tables/{table_name}",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Table
     * Get table schema metadata by table name.
     * @param podId
     * @param tableName
     * @returns TableDetailResponse Successful Response
     * @throws ApiError
     */
    static tableGet(podId, tableName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/tables/{table_name}",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Table
     * Update table metadata/configuration, visibility, or toggle row-level security (enable_rls, empty tables only).
     * @param podId
     * @param tableName
     * @param requestBody
     * @returns TableDetailResponse Successful Response
     * @throws ApiError
     */
    static tableUpdate(podId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/datastore/tables/{table_name}",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Set Row Rules
     * Say which rows each role sees and changes. Needs table.update, and that you see every row of the table yourself. Turns row security on for a shared table; existing rows keep their owner or stay unowned.
     * @param podId
     * @param tableName
     * @param requestBody
     * @returns TableDetailResponse Successful Response
     * @throws ApiError
     */
    static tableAccessSet(podId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/access",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Add Column
     * Add a new column to a table. Column names must be unique and compatible with existing table schema rules.
     * @param podId
     * @param tableName
     * @param requestBody
     * @returns TableDetailResponse Successful Response
     * @throws ApiError
     */
    static tableColumnAdd(podId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/columns",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Remove Column
     * Remove a non-primary, non-system column from a table. System columns and the primary key cannot be removed.
     * @param podId
     * @param tableName
     * @param columnName
     * @returns void
     * @throws ApiError
     */
    static tableColumnRemove(podId, tableName, columnName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/columns/{column_name}",
        path: {
          "pod_id": podId,
          "table_name": tableName,
          "column_name": columnName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Column
     * Add options to an ENUM column, drop a column's foreign key, or both. `options` must include every option the column has now: removing one is refused (422), because rows may already hold it, and sending `options` for a column that is not ENUM is refused too. `drop_foreign_key` works on any column. Sending what the column already is changes nothing.
     * @param podId
     * @param tableName
     * @param columnName
     * @param requestBody
     * @returns TableDetailResponse Successful Response
     * @throws ApiError
     */
    static tableColumnUpdate(podId, tableName, columnName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/columns/{column_name}",
        path: {
          "pod_id": podId,
          "table_name": tableName,
          "column_name": columnName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          409: `The table stayed in use for a few seconds, so nothing was changed; try again.`,
          422: `Validation Error`
        }
      });
    }
    /**
     * Stop People Outside Adding Rows
     * @param podId
     * @param tableName
     * @returns void
     * @throws ApiError
     */
    static tablePublicRowsClose(podId, tableName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/public-rows",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Who Outside May Add Rows
     * @param podId
     * @param tableName
     * @returns TableOpeningResponse Successful Response
     * @throws ApiError
     */
    static tablePublicRowsGet(podId, tableName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/public-rows",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Let People Outside Add Rows
     * Open the table to rows from people outside the pod -- confirmed contacts, or anyone -- for the chosen columns only. Rows are added as the member opening it, who must be able to change the table.
     * @param podId
     * @param tableName
     * @param requestBody
     * @returns TableOpeningResponse Successful Response
     * @throws ApiError
     */
    static tablePublicRowsOpen(podId, tableName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/datastore/tables/{table_name}/public-rows",
        path: {
          "pod_id": podId,
          "table_name": tableName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/tables.ts
  function normalizeCreateTablePayload(payload) {
    if ("table_name" in payload) {
      const { table_name, name, ...rest } = payload;
      return {
        ...rest,
        name: name != null ? name : table_name
      };
    }
    return payload;
  }
  var TablesNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
      __publicField(this, "columns", {
        add: (tableName, request2) => {
          const payload = "column" in request2 ? request2 : { column: request2 };
          return this.client.request(() => TablesService.tableColumnAdd(this.podId(), tableName, payload));
        },
        /** Add ENUM options or drop a foreign key; nothing else about a column changes in place. */
        update: (tableName, columnName, payload) => this.client.request(() => TablesService.tableColumnUpdate(this.podId(), tableName, columnName, payload)),
        remove: (tableName, columnName) => this.client.request(() => TablesService.tableColumnRemove(this.podId(), tableName, columnName))
      });
      /**
       * Who outside the pod may add rows to a table. A form is any page that adds a
       * row through a web widget's key; the table decides which columns it may write.
       */
      __publicField(this, "publicRows", {
        get: (tableName) => this.client.request(() => TablesService.tablePublicRowsGet(this.podId(), tableName)),
        open: (tableName, payload) => this.client.request(() => TablesService.tablePublicRowsOpen(this.podId(), tableName, payload)),
        close: (tableName) => this.client.request(() => TablesService.tablePublicRowsClose(this.podId(), tableName)),
        list: () => this.client.request(() => TablesService.tablePublicRowsList(this.podId()))
      });
    }
    list(options = {}) {
      return this.client.request(() => {
        var _a2;
        return TablesService.tableList(this.podId(), (_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
      });
    }
    create(payload) {
      return this.client.request(() => TablesService.tableCreate(this.podId(), normalizeCreateTablePayload(payload)));
    }
    get(tableName) {
      return this.client.request(() => TablesService.tableGet(this.podId(), tableName));
    }
    update(tableName, payload) {
      return this.client.request(() => TablesService.tableUpdate(this.podId(), tableName, payload));
    }
    /** Say which rows each role sees and changes. Needs table.update and that
     * you see every row yourself. Read rows with `mode: "VISIBLE"` to get all
     * your rules allow; the default stays your own rows. */
    setAccess(tableName, rules) {
      return this.client.request(() => TablesService.tableAccessSet(this.podId(), tableName, rules));
    }
    delete(tableName) {
      return this.client.request(() => TablesService.tableDelete(this.podId(), tableName));
    }
  };

  // src/openapi_client/services/UsersService.ts
  var UsersService = class {
    /**
     * Delete Current User
     * Delete the signed-in person's account, for good. Their profile is erased, they leave every organization, and organizations nobody else is in are deleted with their pods. Work shared with others stays, shown as by "Deleted user". From the answer on, no token the person holds opens anything, this request's included; their sessions and login are removed within moments, after which the address can sign up again. A client should discard its tokens on success. A request for an account already deleted is refused 403 ACCOUNT_INACTIVE before it reaches here. Refused with 409 ACCOUNT_DELETION_SOLE_OWNER while the person is the only owner of an organization others are still in, and with 409 and the billing provider's code while something they pay for stands in the way.
     * @param requestBody
     * @returns AccountDeletionResponse Successful Response
     * @throws ApiError
     */
    static userCurrentDelete(requestBody) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/users/me",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `ACCOUNT_DELETION_CONFIRMATION_MISMATCH: the typed address is not this account's. Nothing changed.`,
          403: `ACCOUNT_INACTIVE: the account was already deleted, or switched off.`,
          409: `ACCOUNT_DELETION_SOLE_OWNER (details.organizations names them), or the billing provider's code. Nothing changed.`,
          422: `Validation Error`,
          503: `ACCOUNT_DELETION_UNAVAILABLE: this deployment bills and has no billing guard. Nothing changed.`
        }
      });
    }
    /**
     * Get Current User
     * Get the current authenticated user's information
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    static userCurrentGet() {
      return request(OpenAPI, {
        method: "GET",
        url: "/users/me"
      });
    }
    /**
     * Get Email Delivery Status
     * Whether this local installation can send email. Local installations only; 404 elsewhere.
     * @returns EmailDeliveryStatusResponse Successful Response
     * @throws ApiError
     */
    static userEmailDeliveryGet() {
      return request(OpenAPI, {
        method: "GET",
        url: "/users/me/email-delivery"
      });
    }
    /**
     * Send A Test Email
     * Send a short test email to the signed-in user's own address with this installation's email settings. Local installations only; 404 elsewhere.
     * @returns EmailDeliveryTestResponse Successful Response
     * @throws ApiError
     */
    static userEmailDeliveryTest() {
      return request(OpenAPI, {
        method: "POST",
        url: "/users/me/email-delivery/test",
        errors: {
          429: `Too many test emails; see Retry-After`
        }
      });
    }
    /**
     * Ensure The Current User Has A Workspace
     * Put the current user in an organization, making one if they belong to none, and say which Lemma they land in. Pending invitations are accepted first, then an organization they already belong to is used, then their company's organization open to their verified work domain is joined; otherwise one is made, with a Lemma everyone in it shares. Safe to repeat: a second call makes nothing new.
     * @param requestBody
     * @returns FirstWorkspaceResponse Successful Response
     * @throws ApiError
     */
    static usersEnsureFirstWorkspace(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/users/me/first-workspace",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get User Profile
     * Get the current user's profile
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    static userProfileGet() {
      return request(OpenAPI, {
        method: "GET",
        url: "/users/me/profile"
      });
    }
    /**
     * Create or Update Profile
     * Create or update the current user's profile
     * @param requestBody
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    static userProfileUpsert(requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/users/me/profile",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Set Whether Shared Chats Use Your Memory
     * Whether agents answering the current user in a group or channel other people read may use what they remember about them. Off until turned on. Their own chats always use it. Returns the user.
     * @param requestBody
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    static usersSharedChatMemorySet(requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/users/me/shared-chat-memory",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Say What The Current User Does
     * Keep what the current user said they do, replacing any earlier answer, and return the user with it. Asked once, at their first start: an answer with no jobs and no `other` records that they skipped, so they are not asked again. Leaves every other preference as it was.
     * @param requestBody
     * @returns UserResponse Successful Response
     * @throws ApiError
     */
    static usersWorkSet(requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/users/me/work",
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/users.ts
  var UsersNamespace = class {
    constructor(client, auth) {
      __publicField(this, "client", client);
      __publicField(this, "auth", auth);
    }
    /** The signed-in user. Calls made while one is in flight share its answer:
     *  components mounting together each asked, one round trip apiece. */
    current() {
      const read = () => this.client.request(() => UsersService.userCurrentGet());
      return this.auth ? this.auth.shareUserRead(read) : read();
    }
    ensureFirstWorkspace(payload = {}) {
      return this.client.request(() => UsersService.usersEnsureFirstWorkspace(payload));
    }
    /** Keep what the signed-in person does, replacing any earlier answer, and
     *  answer with the whole user. `{ jobs: [] }` records that they skipped the
     *  question, so it is not asked again. */
    setWork(payload) {
      return this.changed(this.client.request(() => UsersService.usersWorkSet(payload)));
    }
    /** Whether agents answering you in a chat other people read may use what
     *  they remember about you. */
    setSharedChatMemory(payload) {
      return this.changed(this.client.request(() => UsersService.usersSharedChatMemorySet(payload)));
    }
    /** Whether this local installation can send email. 404 on a server. */
    emailDelivery() {
      return this.client.request(() => UsersService.userEmailDeliveryGet());
    }
    /** Send a test email to the signed-in user's own address. Local installations
     *  only; answers `{ ok, message }`, where `message` is fit to show. */
    sendTestEmail() {
      return this.client.request(() => UsersService.userEmailDeliveryTest());
    }
    getProfile() {
      return this.client.request(() => UsersService.userProfileGet());
    }
    upsertProfile(payload) {
      return this.changed(this.client.request(() => UsersService.userProfileUpsert(payload)));
    }
    /** After a write, a read that started before it, or the auth check's
     *  copy, would answer with the user as they were. */
    async changed(write) {
      var _a2;
      const result = await write;
      (_a2 = this.auth) == null ? void 0 : _a2.forgetRecentUser();
      return result;
    }
    /** Delete the signed-in person's account for good. `confirm_email` is the
     *  account's own address, typed by the person. Every session ends, this one
     *  included; refusals (409 `ACCOUNT_DELETION_SOLE_OWNER`, a billing code,
     *  400 `ACCOUNT_DELETION_CONFIRMATION_MISMATCH`) change nothing. */
    deleteAccount(payload) {
      return this.client.request(() => UsersService.userCurrentDelete(payload));
    }
  };

  // src/openapi_client/services/WorkflowsService.ts
  var WorkflowsService = class {
    /**
     * List Workflow Runs In Pod
     * Recent runs across every workflow in the pod, newest first. Exists so an index that wants 'what has been happening here' makes one request instead of one per workflow. Filter with `status` (repeatable) and `workflow_id`. Each run carries its `title` and, while it has one, the active wait as `waiting_on`.
     * @param podId
     * @param limit
     * @param status
     * @param workflowId
     * @param pageToken
     * @returns WorkflowRunListResponse Successful Response
     * @throws ApiError
     */
    static workflowRunListForPod(podId, limit = 50, status, workflowId, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflow-runs",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "status": status,
          "workflow_id": workflowId,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Workflow Runs Waiting For Current User
     * The current user's approval queue: active form waits assigned to them, with the owning run.
     * @param podId
     * @param limit
     * @param pageToken
     * @returns WorkflowRunWaitAssignmentListResponse Successful Response
     * @throws ApiError
     */
    static workflowRunWaitingAssignedToMe(podId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflow-runs/waiting/assigned-to-me",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Workflow Run
     * Get current state, context, step history, and the active wait (when WAITING) of a workflow run.
     * @param podId
     * @param runId
     * @returns WorkflowRunResponse Successful Response
     * @throws ApiError
     */
    static workflowRunGet(podId, runId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflow-runs/{run_id}",
        path: {
          "pod_id": podId,
          "run_id": runId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Cancel Workflow Run
     * Cancel a non-terminal run. The active wait (if any) is cancelled in the same transaction; late completion events for cancelled waits are dropped. Cancelling a terminal run returns 409.
     * @param podId
     * @param runId
     * @returns WorkflowRunResponse Successful Response
     * @throws ApiError
     */
    static workflowRunCancel(podId, runId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/workflow-runs/{run_id}/cancel",
        path: {
          "pod_id": podId,
          "run_id": runId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Submit Workflow Run Form
     * Submit the form the run is waiting on. `node_id` must match the run's active HUMAN wait (409 when the run is not waiting on a form, 422 on node mismatch, 403 when the wait is assigned to someone else). The submitted `inputs` become the form node's output, available to later nodes as `<node_id>.<field>`.
     * @param podId
     * @param runId
     * @param requestBody
     * @returns WorkflowRunResponse Successful Response
     * @throws ApiError
     */
    static workflowRunFormSubmit(podId, runId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/workflow-runs/{run_id}/form",
        path: {
          "pod_id": podId,
          "run_id": runId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Retry Workflow Run
     * Resume a failed run from the node that failed, keeping every earlier node's output -- an agent step's answer is not produced again. Allowed when the failed node is a function, decision, loop or wait-until node; any other run, or one that has not failed, returns 409.
     * @param podId
     * @param runId
     * @returns WorkflowRunResponse Successful Response
     * @throws ApiError
     */
    static workflowRunRetry(podId, runId) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/workflow-runs/{run_id}/retry",
        path: {
          "pod_id": podId,
          "run_id": runId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Stream Workflow Run
     * Server-sent events carrying the run's state as it advances. The first frame is the current run, so a client needs no separate GET; each later frame is the whole run again rather than a diff, which makes reconnecting a matter of replacing state. A `completed` frame is sent when the run reaches a terminal status, after which the stream closes. Polling remains a valid fallback.
     * @param podId
     * @param runId
     * @returns any Successful Response
     * @throws ApiError
     */
    static workflowRunStream(podId, runId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflow-runs/{run_id}/stream",
        path: {
          "pod_id": podId,
          "run_id": runId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Visualize Workflow Run
     * Render an HTML view of a run overlaid on its workflow graph.
     * @param podId
     * @param runId
     * @returns string Successful Response
     * @throws ApiError
     */
    static workflowRunVisualize(podId, runId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflow-runs/{run_id}/visualize",
        path: {
          "pod_id": podId,
          "run_id": runId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Workflows
     * List all workflows in a pod.
     * @param podId
     * @param limit
     * @param pageToken
     * @returns WorkflowListResponse Successful Response
     * @throws ApiError
     */
    static workflowList(podId, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflows",
        path: {
          "pod_id": podId
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Workflow
     * Create a workflow definition. The graph (`nodes`/`edges`) can be included in this call to create a ready-to-run workflow in one step, or omitted to create a shell and upload the graph later with `workflow.graph.update`.
     * @param podId
     * @param requestBody
     * @returns WorkflowDetailResponse Successful Response
     * @throws ApiError
     */
    static workflowCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/workflows",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete Workflow
     * Delete a workflow definition.
     * @param podId
     * @param workflowName
     * @returns void
     * @throws ApiError
     */
    static workflowDelete(podId, workflowName) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/workflows/{workflow_name}",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get Workflow
     * Get a single workflow definition including graph and start configuration.
     * @param podId
     * @param workflowName
     * @returns WorkflowDetailResponse Successful Response
     * @throws ApiError
     */
    static workflowGet(podId, workflowName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflows/{workflow_name}",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Workflow Metadata
     * Update workflow-level metadata such as description and schedule mode. Workflow names are immutable after creation. Use `workflow.graph.update` for nodes and edges.
     * @param podId
     * @param workflowName
     * @param requestBody
     * @returns WorkflowDetailResponse Successful Response
     * @throws ApiError
     */
    static workflowUpdate(podId, workflowName, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/workflows/{workflow_name}",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Update Workflow Graph
     * Replace the workflow graph. Agent/function node `input_mapping` entries must use explicit typed bindings. Use `{type: "expression", value: "start.payload.issue.key"}` for context lookups and `{type: "literal", value: "abc"}` for fixed JSON values.
     * @param podId
     * @param workflowName
     * @param requestBody
     * @returns WorkflowDetailResponse Successful Response
     * @throws ApiError
     */
    static workflowGraphUpdate(podId, workflowName, requestBody) {
      return request(OpenAPI, {
        method: "PUT",
        url: "/pods/{pod_id}/workflows/{workflow_name}/graph",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * List Workflow Runs
     * List recent runs for a given workflow.
     * @param podId
     * @param workflowName
     * @param limit
     * @param pageToken
     * @returns WorkflowRunListResponse Successful Response
     * @throws ApiError
     */
    static workflowRunList(podId, workflowName, limit = 100, pageToken) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflows/{workflow_name}/runs",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        query: {
          "limit": limit,
          "page_token": pageToken
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Create Workflow Run
     * Create a new run for this workflow. The body is optional and names at most the record the run is about (`about`): the record is read as you (404 when you cannot read it) and becomes `start.payload`, as a table trigger's change would. A run takes no other input: if the workflow's entry node is a FORM node the run is created WAITING on it (see `active_wait` in the response) and input is submitted via `workflow.run.form.submit`; otherwise the run executes immediately. Send an `Idempotency-Key` header to make a retry safe: the same key, from the same person, for the same workflow, returns the run it already created.
     * @param podId
     * @param workflowName
     * @param idempotencyKey
     * @param requestBody
     * @returns WorkflowRunResponse Successful Response
     * @throws ApiError
     */
    static workflowRunCreate(podId, workflowName, idempotencyKey, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/workflows/{workflow_name}/runs",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        headers: {
          "Idempotency-Key": idempotencyKey
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          400: `\`about.record_id\` is not a valid key for the table.`,
          404: `No such workflow, or no record you can read matches \`about\`.`,
          422: `Validation Error`
        }
      });
    }
    /**
     * Visualize Workflow
     * Render an HTML visualization for debugging workflow graph structure.
     * @param podId
     * @param workflowName
     * @returns string Successful Response
     * @throws ApiError
     */
    static workflowVisualize(podId, workflowName) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/workflows/{workflow_name}/visualize",
        path: {
          "pod_id": podId,
          "workflow_name": workflowName
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/streams.ts
  async function* readSSE(stream) {
    const reader = stream.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let eventName;
    let dataLines = [];
    const flush = () => {
      if (dataLines.length === 0) {
        eventName = void 0;
        return null;
      }
      const data = dataLines.join("\n");
      const raw = `${eventName ? `event: ${eventName}
` : ""}${dataLines.map((line) => `data: ${line}`).join("\n")}`;
      const next = {
        event: eventName,
        data,
        raw
      };
      eventName = void 0;
      dataLines = [];
      return next;
    };
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        const trimmed = line.endsWith("\r") ? line.slice(0, -1) : line;
        if (trimmed === "") {
          const event2 = flush();
          if (event2) {
            yield event2;
          }
          continue;
        }
        if (trimmed.startsWith("event:")) {
          eventName = trimmed.slice("event:".length).trim();
          continue;
        }
        if (trimmed.startsWith("data:")) {
          dataLines.push(trimmed.slice("data:".length).trim());
        }
      }
    }
    const event = flush();
    if (event) {
      yield event;
    }
  }
  function parseSSEJson(event) {
    if (!event.data || event.data === "[DONE]") {
      return null;
    }
    try {
      return JSON.parse(event.data);
    } catch {
      return null;
    }
  }

  // src/namespaces/workflows.ts
  var WorkflowRunStreamInterruptedError = class extends Error {
    constructor(message, lastRun) {
      super(message);
      __publicField(this, "lastRun", lastRun);
      __publicField(this, "name", "WorkflowRunStreamInterruptedError");
    }
  };
  var WorkflowsNamespace = class {
    constructor(client, http, podId) {
      __publicField(this, "client", client);
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
      __publicField(this, "graph", {
        update: (workflowName, graph) => this.client.request(() => WorkflowsService.workflowGraphUpdate(this.podId(), workflowName, graph))
      });
      __publicField(this, "runs", {
        /**
         * Create a run. A run takes no free-form input: when the workflow starts
         * with a form, the returned run is WAITING with `active_wait` describing
         * the form to render and submit via `runs.submitForm`. `about` names the
         * one record the run is about: it is read as you (404 when you cannot)
         * and becomes `start.payload`, as a table trigger's change would.
         */
        create: (workflowName, options = {}) => this.client.request(
          () => WorkflowsService.workflowRunCreate(
            this.podId(),
            workflowName,
            options.idempotencyKey,
            options.about ? { about: { table: options.about.table, record_id: options.about.recordId } } : void 0
          )
        ),
        list: (workflowName, options = {}) => this.client.request(
          () => {
            var _a2;
            return WorkflowsService.workflowRunList(this.podId(), workflowName, (_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
          }
        ),
        /**
         * Runs across every workflow in the pod, newest first. Filter by
         * `status` (any of) and `workflowId`. Each run carries its `title` and,
         * while it has one, its active wait as `waiting_on`.
         */
        listInPod: (options = {}) => this.client.request(
          () => {
            var _a2;
            return WorkflowsService.workflowRunListForPod(
              this.podId(),
              (_a2 = options.limit) != null ? _a2 : 50,
              options.status,
              options.workflowId,
              options.pageToken
            );
          }
        ),
        waitingAssignedToMe: (options = {}) => this.client.request(
          () => {
            var _a2;
            return WorkflowsService.workflowRunWaitingAssignedToMe(this.podId(), (_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
          }
        ),
        get: (runId, podId = this.podId()) => this.client.request(() => WorkflowsService.workflowRunGet(podId, runId)),
        /** Submit the form a run is waiting on. node_id must match active_wait.node_id. */
        submitForm: (runId, payload, podId = this.podId()) => this.client.request(() => WorkflowsService.workflowRunFormSubmit(podId, runId, payload)),
        visualize: (runId, podId = this.podId()) => this.client.request(() => WorkflowsService.workflowRunVisualize(podId, runId)),
        cancel: (runId, podId = this.podId()) => this.client.request(() => WorkflowsService.workflowRunCancel(podId, runId)),
        /**
         * Resume a failed run from the node that failed, keeping every earlier
         * node's output. Refused (409) unless that node is a function, decision,
         * loop or wait-until node.
         */
        retry: (runId, podId = this.podId()) => this.http.request("POST", `/pods/${podId}/workflow-runs/${runId}/retry`),
        /**
         * Server-sent events carrying a run's state as it advances: the raw body,
         * for a caller that reads the frames itself (see `readSSE`). The first
         * frame is the whole run and so is every later one, so reconnecting is a
         * matter of replacing state. `watch` reads the frames for you.
         */
        stream: (runId, options = {}) => {
          var _a2;
          return this.http.stream(`/pods/${(_a2 = options.podId) != null ? _a2 : this.podId()}/workflow-runs/${runId}/stream`, {
            signal: options.signal
          });
        },
        /**
         * The run, each time it changes, starting with how it stands now. Ends
         * after the run reaches a terminal status (the `completed` frame) or when
         * `signal` aborts. Throws `WorkflowRunStreamInterruptedError` when the
         * stream stops before either: watch again to carry on.
         */
        watch: (runId, options = {}) => this.watchRun(runId, options)
      });
    }
    list(options = {}) {
      return this.client.request(() => {
        var _a2;
        return WorkflowsService.workflowList(this.podId(), (_a2 = options.limit) != null ? _a2 : 100, options.pageToken);
      });
    }
    create(payload) {
      return this.client.request(() => WorkflowsService.workflowCreate(this.podId(), payload));
    }
    get(workflowName) {
      return this.client.request(() => WorkflowsService.workflowGet(this.podId(), workflowName));
    }
    update(workflowName, payload) {
      return this.client.request(() => WorkflowsService.workflowUpdate(this.podId(), workflowName, payload));
    }
    delete(workflowName) {
      return this.client.request(() => WorkflowsService.workflowDelete(this.podId(), workflowName));
    }
    visualize(workflowName) {
      return this.client.request(() => WorkflowsService.workflowVisualize(this.podId(), workflowName));
    }
    async *watchRun(runId, options) {
      var _a2;
      let last;
      for await (const event of readSSE(await this.runs.stream(runId, options))) {
        const frame = parseSSEJson(event);
        if (!(frame == null ? void 0 : frame.data)) continue;
        if (frame.type === "error") {
          throw new WorkflowRunStreamInterruptedError(String(frame.data), last);
        }
        last = frame.data;
        yield frame.data;
        if (frame.type === "completed") return;
      }
      if ((_a2 = options.signal) == null ? void 0 : _a2.aborted) return;
      throw new WorkflowRunStreamInterruptedError(
        "The run's stream closed before the run finished. Watch it again to continue.",
        last
      );
    }
  };

  // src/namespaces/widgets.ts
  var WidgetsNamespace = class {
    constructor(http, podId) {
      __publicField(this, "http", http);
      __publicField(this, "podId", podId);
    }
    /**
     * Mint a short-lived, signed embed URL for a conversation widget. The widget
     * serve route is authenticated; this returns a URL the iframe can load even
     * when the session cookie is not sent in a cross-site/embedded context.
     */
    embedUrl(payload) {
      return this.http.request(
        "POST",
        `/pods/${this.podId()}/widgets/${payload.conversation_id}/${payload.tool_call_id}/embed-token`
      );
    }
  };

  // src/namespaces/machines.ts
  function machinePathRef(ref, podId) {
    const trimmed = ref.trim();
    if (!trimmed) throw new Error("A machine ref is required.");
    let pathForm = trimmed.replace(/^pod:([^/:]+)\/(.+)$/, "pod:$1:$2");
    if (podId && /^pod:[^:]+$/.test(pathForm)) {
      pathForm = `pod:${podId}:${pathForm.slice("pod:".length)}`;
    }
    return pathForm.split(":").map(encodeURIComponent).join(":");
  }
  var MAX_READ_BYTES = 8 * 1024 * 1024;
  function rangeHeader(range) {
    return { Range: `bytes=${range.start}-${range.end}` };
  }
  function rangeHonoured(status, contentRange, start) {
    if (contentRange) {
      const match = /^bytes (\d+)-\d+\/(?:\d+|\*)$/.exec(contentRange.trim());
      return match !== null && Number(match[1]) === start;
    }
    return status === 206;
  }
  function cutShort(status, contentRange, received) {
    if (status !== 206 || !contentRange) return false;
    const match = /^bytes (\d+)-\d+\/(\d+)$/.exec(contentRange.trim());
    return match !== null && Number(match[1]) + received < Number(match[2]);
  }
  var POLL_BURST = 10;
  var POLL_EVERY_MS = 1e3;
  function pause(ms, signal) {
    if (ms <= 0 || (signal == null ? void 0 : signal.aborted)) return Promise.resolve();
    return new Promise((resolve2) => {
      const done = () => {
        clearTimeout(timer);
        signal == null ? void 0 : signal.removeEventListener("abort", done);
        resolve2();
      };
      const timer = setTimeout(done, ms);
      signal == null ? void 0 : signal.addEventListener("abort", done);
    });
  }
  var STOPPED_STATES = /* @__PURE__ */ new Set(["succeeded", "failed", "cancelled", "timed_out"]);
  var MachineExecution = class {
    constructor(machines, ref, process2) {
      __publicField(this, "machines", machines);
      __publicField(this, "ref", ref);
      __publicField(this, "process", process2);
      __publicField(this, "socket", null);
    }
    get id() {
      return this.process.id;
    }
    [Symbol.asyncIterator]() {
      return this.events()[Symbol.asyncIterator]();
    }
    /**
     * Every event from after `after`, ending with the exit -- or with no exit,
     * from the moment `signal` is aborted. Give one to a reader that may lose
     * interest while the process is quiet: leaving the loop only stops the
     * asking when the next event comes.
     */
    async *events(after = 0, options = {}) {
      var _a2;
      const { signal } = options;
      let sequence = after;
      const factory = this.machines.webSocketFactory();
      if (factory && !(signal == null ? void 0 : signal.aborted)) {
        for await (const event of this.streamed(factory, sequence, signal)) {
          if (signal == null ? void 0 : signal.aborted) return;
          if (event.type === "output") sequence = event.sequence;
          yield event;
          if (event.type === "exit") return;
        }
      }
      let left = POLL_BURST;
      let at = Date.now();
      while (!(signal == null ? void 0 : signal.aborted)) {
        let page;
        try {
          page = await this.machines.processes.output(this.ref, this.id, {
            after: sequence,
            waitSeconds: this.machines.pollWaitSeconds,
            signal
          });
        } catch (error) {
          if (signal == null ? void 0 : signal.aborted) return;
          throw error;
        }
        for (const chunk of page.chunks) {
          if (signal == null ? void 0 : signal.aborted) return;
          yield { type: "output", sequence: chunk.sequence, channel: chunk.channel, data: chunk.data };
        }
        if (signal == null ? void 0 : signal.aborted) return;
        sequence = Math.max(sequence, page.next_sequence);
        if (page.exit_code != null || STOPPED_STATES.has(page.state)) {
          yield { type: "exit", state: page.state, exit_code: (_a2 = page.exit_code) != null ? _a2 : null };
          return;
        }
        const now = Date.now();
        left = Math.min(POLL_BURST, left + (now - at) / POLL_EVERY_MS) - 1;
        at = now;
        if (left < 0) await pause(-left * POLL_EVERY_MS, signal);
      }
    }
    /** The exit, having read (and dropped) all the output before it. */
    async wait() {
      for await (const event of this.events()) {
        if (event.type === "exit") return { state: event.state, exit_code: event.exit_code };
      }
      throw new Error("The process ended without an exit event.");
    }
    /** Type into the process: over its socket when one is open, else by request. */
    async input(data) {
      var _a2;
      if (((_a2 = this.socket) == null ? void 0 : _a2.readyState) === 1) {
        this.socket.send(JSON.stringify({ type: "input", data }));
        return;
      }
      await this.machines.processes.input(this.ref, this.id, { data });
    }
    async resize(cols, rows) {
      var _a2;
      if (((_a2 = this.socket) == null ? void 0 : _a2.readyState) === 1) {
        this.socket.send(JSON.stringify({ type: "resize", cols, rows }));
        return;
      }
      await this.machines.processes.resize(this.ref, this.id, { cols, rows });
    }
    kill() {
      return this.machines.processes.kill(this.ref, this.id);
    }
    async *streamed(factory, after, signal) {
      const queue = [];
      let closed = false;
      let wake = null;
      const notify = () => {
        wake == null ? void 0 : wake();
        wake = null;
      };
      let socket;
      try {
        socket = new factory(this.machines.processStreamUrl(this.ref, this.id, after));
      } catch {
        return;
      }
      this.socket = socket;
      const hangUp = () => {
        if (this.socket === socket) this.socket = null;
        if (socket.readyState === 0 || socket.readyState === 1) socket.close();
      };
      socket.onmessage = (message) => {
        if (signal == null ? void 0 : signal.aborted) return;
        try {
          const event = JSON.parse(String(message.data));
          if (event.type === "output" || event.type === "exit") queue.push(event);
        } catch {
        }
        notify();
      };
      socket.onclose = () => {
        closed = true;
        notify();
      };
      socket.onerror = () => {
        closed = true;
        notify();
      };
      const leave = () => {
        closed = true;
        queue.length = 0;
        hangUp();
        notify();
      };
      signal == null ? void 0 : signal.addEventListener("abort", leave, { once: true });
      try {
        while (!(signal == null ? void 0 : signal.aborted)) {
          const next = queue.shift();
          if (next) {
            yield next;
            if (next.type === "exit") return;
            continue;
          }
          if (closed) return;
          await new Promise((resolve2) => {
            wake = resolve2;
          });
        }
      } finally {
        signal == null ? void 0 : signal.removeEventListener("abort", leave);
        hangUp();
      }
    }
  };
  var MachinesNamespace = class {
    constructor(http, options = {}) {
      __publicField(this, "http", http);
      __publicField(this, "options", options);
      __publicField(this, "pollWaitSeconds");
      __publicField(this, "processes");
      __publicField(this, "files");
      __publicField(this, "previews");
      __publicField(this, "browser");
      var _a2;
      this.pollWaitSeconds = (_a2 = options.pollWaitSeconds) != null ? _a2 : 20;
      this.processes = new MachineProcessesApi(this);
      this.files = new MachineFilesApi(this);
      this.previews = new MachinePreviewsApi(this);
      this.browser = new MachineBrowserApi(this);
    }
    podMachines(podId) {
      var _a2, _b;
      const chosen = podId != null ? podId : (_b = (_a2 = this.options).podId) == null ? void 0 : _b.call(_a2);
      if (!chosen) {
        throw new Error("podId is required for a pod's machines: pass it, or bind the client to a pod.");
      }
      return `/pods/${encodeURIComponent(chosen)}/machines`;
    }
    /** @internal The pod a process on `ref` is asked to work in. A pod's
     *  machine has its own, so none is named for one. */
    processPod(ref, podId) {
      var _a2, _b;
      return ref.startsWith("pod:") ? void 0 : podId != null ? podId : (_b = (_a2 = this.options).podId) == null ? void 0 : _b.call(_a2);
    }
    /** @internal A request. */
    call(method, path, options = {}) {
      return this.http.request(method, path, options);
    }
    /** @internal `call`, for a response that is bytes. */
    bytes(path, headers) {
      return this.http.requestBytesResponse("GET", path, { headers });
    }
    /** @internal */
    webSocketFactory() {
      if (this.options.WebSocket !== void 0) return this.options.WebSocket;
      const global2 = globalThis.WebSocket;
      return global2 != null ? global2 : null;
    }
    /** @internal The URL of a process's output socket. */
    processStreamUrl(ref, processId, after = 0) {
      var _a2, _b;
      const query = new URLSearchParams();
      if (after) query.set("after", String(after));
      const token = (_b = (_a2 = this.options).bearerToken) == null ? void 0 : _b.call(_a2);
      if (token) query.set("access_token", token);
      const base = this.http.getBaseUrl().replace(/^http/, "ws");
      const encoded = query.toString();
      const suffix = encoded ? `?${encoded}` : "";
      return `${base}${machinePath(ref)}/processes/${encodeURIComponent(processId)}/stream${suffix}`;
    }
    /** The person's own default machine. */
    me() {
      return this.get("me");
    }
    get(ref) {
      return this.call("GET", machinePath(ref));
    }
    /** Every machine the caller can see, or only a pod's. */
    async list(options = {}) {
      const response = await this.call("GET", "/machines", {
        params: { pod_id: options.podId }
      });
      return response.machines;
    }
    /**
     * Whether the machine is ready, without starting anything.
     *
     * `ready` it is running; `downloading` it is fetching its image, which the
     * first start after an update does; `starting` it is coming up; `asleep` it
     * is not running and starts on first use; `unavailable` it could not be asked.
     */
    startup(ref) {
      return this.call("GET", `${machinePath(ref)}/startup`);
    }
    /** Let the machine go to sleep now rather than when it idles out. */
    release(ref) {
      return this.call("POST", `${machinePath(ref)}:release`);
    }
    restart(ref) {
      return this.call("POST", `${machinePath(ref)}:restart`);
    }
    /**
     * Put parts of a machine back as they started. `home` erases files and
     * needs `confirm`; `forgetLogins` also signs the browser out.
     */
    reset(ref, options) {
      return this.call("POST", `${machinePath(ref)}:reset`, {
        body: {
          scopes: options.scopes,
          ...options.confirm !== void 0 ? { confirm: options.confirm } : {},
          ...options.forgetLogins !== void 0 ? { forget_logins: options.forgetLogins } : {}
        }
      });
    }
    /** The sizes and limits the caller's plan allows. */
    policy(options = {}) {
      return this.call("GET", "/machines:policy", { params: { pod_id: options.podId } });
    }
    /** Start a command and follow it: see `MachineExecution`. */
    async exec(ref, options) {
      const process2 = await this.processes.start(ref, options);
      return new MachineExecution(this, ref, process2);
    }
    /**
     * Run a command to the end and return its exit code and output -- the
     * Python SDK's `machines.run`.
     *
     *     const result = await client.machines.run("me", { command: "python --version" });
     *     console.log(result.exitCode, result.output);
     */
    async run(ref, options) {
      const execution = await this.exec(ref, options);
      const events = [];
      let state = "";
      let exitCode = null;
      for await (const event of execution) {
        if (event.type === "output") {
          events.push(event);
        } else {
          state = event.state;
          exitCode = event.exit_code;
        }
      }
      const written = (keep) => events.filter((event) => keep(event.channel)).map((event) => event.data).join("");
      return {
        exitCode,
        state,
        events,
        output: written(() => true),
        stdout: written((channel) => channel !== "stderr"),
        stderr: written((channel) => channel === "stderr"),
        ok: exitCode === 0
      };
    }
    // -- a pod's machines: the client's pod unless `podId` says otherwise -------
    /** Create a machine for a pod. */
    create(options) {
      const body = {
        name: options.name,
        display_name: options.displayName,
        template: options.template,
        size: options.size,
        run_slots: options.runSlots
      };
      return this.call("POST", this.podMachines(options.podId), { body });
    }
    /** Change a pod machine's display name, size or run slots. */
    update(name, changes, options = {}) {
      const body = {};
      if (changes.displayName !== void 0) body.display_name = changes.displayName;
      if (changes.size !== void 0) body.size = changes.size;
      if (changes.runSlots !== void 0) body.run_slots = changes.runSlots;
      return this.call("PATCH", `${this.podMachines(options.podId)}/${encodeURIComponent(name)}`, {
        body
      });
    }
    delete(name, options = {}) {
      return this.call("DELETE", `${this.podMachines(options.podId)}/${encodeURIComponent(name)}`);
    }
    /** Which agents and functions may use a pod machine. */
    grants(name, options = {}) {
      return this.call("GET", `${this.podMachines(options.podId)}/${encodeURIComponent(name)}/grants`);
    }
    /** Replace which agents and functions may use a pod machine. People need
     *  no grant: their pod role decides. */
    setGrants(name, grants, options = {}) {
      return this.call(
        "PUT",
        `${this.podMachines(options.podId)}/${encodeURIComponent(name)}/grants`,
        { body: grants }
      );
    }
  };
  function machinePath(ref) {
    return `/machines/${machinePathRef(ref)}`;
  }
  var MachineProcessesApi = class {
    constructor(machines) {
      __publicField(this, "machines", machines);
    }
    start(ref, options) {
      return this.machines.call("POST", `${machinePath(ref)}/processes`, {
        body: {
          command: options.command,
          cwd: options.cwd,
          env: options.env,
          tty: options.tty,
          timeout_seconds: options.timeoutSeconds,
          service: options.service,
          restart_on_resume: options.restartOnResume,
          run_id: options.runId,
          pod_id: this.machines.processPod(ref, options.podId),
          git_credentials: options.gitCredentials
        }
      });
    }
    async list(ref) {
      const response = await this.machines.call(
        "GET",
        `${machinePath(ref)}/processes`
      );
      return response.processes;
    }
    get(ref, processId) {
      return this.machines.call("GET", processPath(ref, processId));
    }
    /** A page of output after `after`, waiting up to `waitSeconds` for some, or
     *  until `signal` calls it off. */
    output(ref, processId, options = {}) {
      return this.machines.call("GET", `${processPath(ref, processId)}/output`, {
        params: { after: options.after || void 0, wait_seconds: options.waitSeconds || void 0 },
        signal: options.signal
      });
    }
    input(ref, processId, input) {
      return this.machines.call("POST", `${processPath(ref, processId)}:input`, {
        body: "data" in input ? { data: input.data } : { data_base64: input.dataBase64 }
      });
    }
    resize(ref, processId, size) {
      return this.machines.call("POST", `${processPath(ref, processId)}:resize`, { body: size });
    }
    kill(ref, processId) {
      return this.machines.call("DELETE", processPath(ref, processId));
    }
  };
  function processPath(ref, processId) {
    return `${machinePath(ref)}/processes/${encodeURIComponent(processId)}`;
  }
  var MachineFilesApi = class {
    constructor(machines) {
      __publicField(this, "machines", machines);
    }
    /**
     * One directory. Does not start a paused machine unless `wake` is set,
     * which is the point of `sleeping`: a file pane that started a machine on
     * every render would hold compute open for as long as it was on screen.
     */
    list(ref, options = {}) {
      return this.machines.call("GET", `${machinePath(ref)}/files`, {
        params: {
          path: options.path || void 0,
          wake: options.wake || void 0,
          // From a previous response's `next_after`.
          after: options.after || void 0
        }
      });
    }
    stat(ref, path) {
      return this.machines.call("GET", `${machinePath(ref)}/files:stat`, { params: { path } });
    }
    /**
     * A file, or a slice of one. `range` sends an HTTP `Range` and gets a 206
     * back, which is how a file past the server's single-read ceiling is
     * reachable at all; `readWhole` does that for you.
     *
     * Without a slice asked for, this is the whole file: a file past the
     * ceiling comes back as a 206 naming its total, and the rest is read in
     * ranges and stitched on, rather than handing back the first 8 MiB as if
     * it were all of it.
     */
    async read(ref, path, options = {}) {
      const answer = await this.machines.bytes(
        contentPath(ref, path, options),
        options.range ? rangeHeader(options.range) : void 0
      );
      const asked2 = options.range !== void 0 || options.offset !== void 0 || options.length !== void 0;
      if (asked2 || !cutShort(answer.status, answer.contentRange, answer.blob.size)) {
        return answer.blob;
      }
      const rest = await this.readFrom(ref, path, answer.blob.size, MAX_READ_BYTES);
      return new Blob([answer.blob, rest]);
    }
    /**
     * A whole file, however big, in as many requests as that takes.
     *
     * The server caps one read at 8 MiB. Ranges are requested in order and
     * stitched until the server returns a short slice, so the size is
     * discovered rather than trusted: `sizeBytes` is only a hint that lets a
     * small file skip straight to one unranged read, and 0 is always correct.
     * `chunk` is clamped to the ceiling, because asking for more got 8 MiB back
     * and advanced the cursor past bytes never read.
     */
    async readWhole(ref, path, sizeBytes = 0, chunk = MAX_READ_BYTES) {
      const step = Math.min(Math.max(Math.floor(chunk), 1), MAX_READ_BYTES);
      if (sizeBytes > 0 && sizeBytes <= step) return this.read(ref, path);
      return this.readFrom(ref, path, 0, step);
    }
    /** Everything from byte `start` on, in ranges of `step`. */
    async readFrom(ref, path, start, step) {
      const parts = [];
      for (; ; ) {
        let part;
        let honoured;
        try {
          const answer = await this.machines.bytes(
            contentPath(ref, path),
            rangeHeader({ start, end: start + step - 1 })
          );
          part = answer.blob;
          honoured = rangeHonoured(answer.status, answer.contentRange, start);
        } catch (error) {
          if (error instanceof ApiError && error.statusCode === 416) break;
          throw error;
        }
        if (!honoured) {
          if (start === 0 && part.size < MAX_READ_BYTES) return part;
          throw new Error(
            `The server ignored the Range header reading "${path}" at byte ${start}; stopping rather than stitching repeated copies of the file.`
          );
        }
        if (part.size === 0) break;
        parts.push(part);
        start += part.size;
        if (part.size < step) break;
      }
      return new Blob(parts);
    }
    /** Write a file, replacing whatever was there. */
    write(ref, path, content) {
      return this.machines.call("PUT", `${machinePath(ref)}/files:content`, {
        params: { path },
        rawBody: content,
        headers: { "Content-Type": "application/octet-stream" }
      });
    }
    delete(ref, path, options = {}) {
      return this.machines.call("DELETE", `${machinePath(ref)}/files`, {
        params: { path, recursive: options.recursive || void 0 }
      });
    }
    move(ref, source, destination) {
      return this.machines.call("POST", `${machinePath(ref)}/files:move`, {
        body: { source, destination }
      });
    }
    /** Copy between the machine and a pod's files, in either direction. */
    sync(ref, options) {
      return this.machines.call("POST", `${machinePath(ref)}/files:sync`, {
        body: {
          direction: options.direction,
          machine_path: options.machinePath,
          pod_id: options.podId,
          pod_path: options.podPath
        }
      });
    }
  };
  function contentPath(ref, path, options = {}) {
    const query = new URLSearchParams({ path });
    if (options.offset) query.set("offset", String(options.offset));
    if (options.length) query.set("length", String(options.length));
    return `${machinePath(ref)}/files:content?${query.toString()}`;
  }
  var MachinePreviewsApi = class {
    constructor(machines) {
      __publicField(this, "machines", machines);
    }
    /**
     * A URL for a port on the machine. `private` previews ask whoever opens
     * them to be signed in as somebody who may use the machine; `link` ones
     * work for anyone holding the URL until they expire or are revoked.
     */
    create(ref, options) {
      var _a2;
      return this.machines.call("POST", `${machinePath(ref)}/previews`, {
        body: {
          port: options.port,
          visibility: (_a2 = options.visibility) != null ? _a2 : "private",
          ...options.ttlSeconds !== void 0 ? { ttl_seconds: options.ttlSeconds } : {}
        }
      });
    }
    async list(ref) {
      const response = await this.machines.call(
        "GET",
        `${machinePath(ref)}/previews`
      );
      return response.previews;
    }
    revoke(ref, previewId) {
      return this.machines.call(
        "DELETE",
        `${machinePath(ref)}/previews/${encodeURIComponent(previewId)}`
      );
    }
  };
  var MachineBrowserApi = class {
    constructor(machines) {
      __publicField(this, "machines", machines);
    }
    /** Whether the machine's browser can be watched, without starting anything. */
    status(ref) {
      return this.machines.call("GET", `${machinePath(ref)}/browser`);
    }
    /**
     * A signed, short-lived URL for the live browser view. Minting one starts
     * the machine if it is paused, so ask whether it is awake first.
     */
    access(ref, options = {}) {
      var _a2;
      return this.machines.call("POST", `${machinePath(ref)}/browser:access`, {
        body: { ttl_seconds: (_a2 = options.ttlSeconds) != null ? _a2 : 1800 }
      });
    }
    /**
     * Fit the browser's display to the pane showing it. `size` is what it
     * became, which may be smaller than asked; `null` when nothing could be
     * resized, which is not an error.
     */
    display(ref, size) {
      return this.machines.call("POST", `${machinePath(ref)}/browser:display`, { body: size });
    }
    navigate(ref, url) {
      return this.machines.call("POST", `${machinePath(ref)}/browser:navigate`, { body: { url } });
    }
    /**
     * One of the toolbar's browser commands, e.g. `{ command: "back" }` or
     * `{ command: "navigate", url: "https://example.com" }`; the open tabs
     * afterwards. The set is closed: back, forward, reload, navigate, tabs,
     * activate, close. 409 when the browser cannot do it right now.
     */
    command(ref, action) {
      return this.machines.call("POST", `${machinePath(ref)}/browser:command`, { body: { action } });
    }
    /** Report how a live screen session went (transport, fps, latency). */
    beacon(ref, report) {
      return this.machines.call("POST", `${machinePath(ref)}/browser:beacon`, { body: report });
    }
    /** What page the browser signing in to `origin` is actually showing. */
    currentPageUrl(ref, origin) {
      return this.machines.call("GET", `${machinePath(ref)}/browser/current-page-url`, {
        params: { origin }
      });
    }
    /** The sites the browser is signed in to. `wake` starts a paused machine to ask. */
    logins(ref, options = {}) {
      return this.machines.call("GET", `${machinePath(ref)}/browser/logins`, {
        params: { wake: options.wake || void 0 }
      });
    }
    /** Sign the browser out of a site. */
    forgetLogin(ref, site) {
      return this.machines.call(
        "DELETE",
        `${machinePath(ref)}/browser/logins/${encodeURIComponent(site)}`
      );
    }
  };

  // src/namespaces/web-logins.ts
  var WebLoginsNamespace = class {
    constructor(http) {
      __publicField(this, "http", http);
    }
    /**
     * Every site the browser is signed in to.
     *
     * Not paged: this is what one browser is holding, not a table that grows.
     * `wake` is off by default so that rendering the list is never what starts
     * somebody's computer — a paused one answers `sleeping`.
     */
    list(options = {}) {
      const params = {};
      if (options.wake) params.wake = "true";
      return this.http.request("GET", "/web-logins", { params });
    }
    /**
     * Sign the browser out of a site.
     *
     * Really signs it out, which its predecessor did not: that removed Lemma's
     * encrypted copy and left the browser as it was. Needs the computer
     * running, and says so rather than reporting a success it did not achieve.
     */
    remove(origin) {
      return this.http.request("DELETE", "/web-logins", {
        params: { origin }
      });
    }
    /** What a sign-in link is asking for, addressed by the pause it is for.
     *
     * The conversation and tool call are a lookup, not a credential: the server
     * resolves both against the caller's own session, so a forwarded link answers
     * exactly as an invented one does.
     */
    pendingSignIn(conversationId, toolCallId) {
      return this.http.request(
        "GET",
        `/web-logins/sign-ins/${encodeURIComponent(conversationId)}/${encodeURIComponent(toolCallId)}`
      );
    }
    /**
     * Say whether you signed in, so the waiting run can carry on.
     *
     * One call for both answers because it is one answer. Nothing is stored:
     * the browser holds the session, so finishing is the person finishing. The
     * reply says whether the site stopped asking, which the agent is told.
     */
    answerSignIn(conversationId, toolCallId, options) {
      return this.http.request(
        "POST",
        `/web-logins/sign-ins/${encodeURIComponent(conversationId)}/${encodeURIComponent(toolCallId)}/answer`,
        { body: { signed_in: options.signedIn } }
      );
    }
  };

  // src/datastore-changes.ts
  var RECONNECT_BASE_DELAY_MS = 500;
  var RECONNECT_MAX_DELAY_MS = 3e4;
  var IDLE_CLOSE_MS = 1e3;
  var STEADY_AFTER_MS = 1e4;
  var PING_INTERVAL_MS = 25e3;
  var WS_UNAUTHENTICATED = 4401;
  var WS_FORBIDDEN = 4403;
  var WS_NOT_FOUND = 4404;
  var ERROR_UNAVAILABLE = "unavailable";
  function reconnectDelayMs(attempt) {
    const ceiling = Math.min(
      RECONNECT_MAX_DELAY_MS,
      RECONNECT_BASE_DELAY_MS * 2 ** Math.max(0, attempt)
    );
    return Math.random() * ceiling;
  }
  var UnresolvableApiUrl = class extends Error {
  };
  function absoluteApiUrl(apiUrl) {
    var _a2;
    if (/^[a-z][a-z\d+.-]*:/i.test(apiUrl)) return apiUrl;
    const origin = (_a2 = globalThis.location) == null ? void 0 : _a2.origin;
    if (!origin || origin === "null") {
      throw new UnresolvableApiUrl(
        `Datastore change stream: apiUrl "${apiUrl}" is relative and there is no page origin to resolve it against; pass an absolute URL`
      );
    }
    return new URL(apiUrl, origin).toString();
  }
  function liveWsUrl(apiUrl, podId, token) {
    const root = absoluteApiUrl(apiUrl).replace(/\/$/, "").replace(/^http(s?):\/\//, "ws$1://");
    const url = new URL(`${root}/pods/${podId}/live`);
    if (token) url.searchParams.set("access_token", token);
    return url.toString();
  }
  function frameCursor(frame) {
    var _a2;
    const cursor = (_a2 = frame.cursor) != null ? _a2 : frame.stream_id;
    return typeof cursor === "string" && cursor ? cursor : void 0;
  }
  var Subscription = class {
    constructor(id, options) {
      __publicField(this, "id", id);
      __publicField(this, "options", options);
      __publicField(this, "status", null);
      __publicField(this, "stopped", false);
      __publicField(this, "cursor");
      /** Consecutive `unavailable` refusals since the last `subscribed`. */
      __publicField(this, "retryAttempt", 0);
      __publicField(this, "retryTimer", null);
      this.cursor = options.since;
    }
    setStatus(next) {
      var _a2, _b;
      if (this.status === next) return;
      this.status = next;
      (_b = (_a2 = this.options).onStatus) == null ? void 0 : _b.call(_a2, next);
    }
    cancelRetry() {
      if (this.retryTimer != null) clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
    subscribeFrame() {
      var _a2;
      const frame = {
        op: "subscribe",
        id: this.id,
        topic: "records"
      };
      if (this.options.table) frame.table = this.options.table;
      if ((_a2 = this.options.ops) == null ? void 0 : _a2.length) frame.ops = this.options.ops;
      if (this.options.when) frame.when = this.options.when;
      if (this.options.mode) frame.mode = this.options.mode;
      if (this.cursor) frame.since = this.cursor;
      return JSON.stringify(frame);
    }
  };
  var LiveConnection = class {
    constructor(apiUrl, auth, podId, useCookie, onDispose) {
      __publicField(this, "apiUrl", apiUrl);
      __publicField(this, "auth", auth);
      __publicField(this, "podId", podId);
      __publicField(this, "useCookie", useCookie);
      __publicField(this, "onDispose", onDispose);
      __publicField(this, "socket", null);
      __publicField(this, "ready", false);
      __publicField(this, "readyAt", 0);
      __publicField(this, "attempt", 0);
      __publicField(this, "authRefreshed", false);
      /** A refresh is out: the socket is opened again with what it returns. */
      __publicField(this, "refreshing", false);
      /**
       * The token a refresh after 4401 returned, presented on the next connect.
       * `getAccessToken` alone may answer with the token the client was built
       * with -- a token-mode client's is fixed -- and the reconnect would then
       * be refused with the same token that was just renewed.
       */
      __publicField(this, "renewedToken", null);
      __publicField(this, "reconnectTimer", null);
      __publicField(this, "idleTimer", null);
      __publicField(this, "pingTimer", null);
      __publicField(this, "connecting", false);
      __publicField(this, "nextId", 1);
      __publicField(this, "closed", false);
      __publicField(this, "subscriptions", /* @__PURE__ */ new Map());
    }
    get isClosed() {
      return this.closed;
    }
    add(options) {
      if (this.idleTimer != null) {
        clearTimeout(this.idleTimer);
        this.idleTimer = null;
      }
      const subscription = new Subscription(`s${this.nextId++}`, options);
      this.subscriptions.set(subscription.id, subscription);
      subscription.setStatus(
        this.ready || this.attempt === 0 ? "connecting" : "reconnecting"
      );
      if (this.ready) this.send(subscription.subscribeFrame());
      else this.ensureConnecting();
      return subscription;
    }
    remove(subscription) {
      subscription.cancelRetry();
      if (!this.subscriptions.delete(subscription.id)) return;
      if (this.ready)
        this.send(
          JSON.stringify({ op: "unsubscribe", id: subscription.id })
        );
      if (this.subscriptions.size === 0 && this.idleTimer == null) {
        this.idleTimer = setTimeout(() => {
          this.idleTimer = null;
          if (this.subscriptions.size === 0) this.dispose();
        }, IDLE_CLOSE_MS);
      }
    }
    send(text) {
      var _a2;
      try {
        (_a2 = this.socket) == null ? void 0 : _a2.send(text);
      } catch {
      }
    }
    ensureConnecting() {
      if (this.socket || this.connecting || this.refreshing || this.reconnectTimer != null || this.closed)
        return;
      void this.connect();
    }
    async connect() {
      var _a2, _b;
      if (this.closed) return;
      this.connecting = true;
      let token = null;
      if (!this.useCookie) {
        token = this.renewedToken;
        this.renewedToken = null;
        if (!token) {
          try {
            token = await this.auth.getAccessToken();
          } catch {
            token = null;
          }
        }
      }
      this.connecting = false;
      if (this.closed || this.subscriptions.size === 0) return;
      let url;
      try {
        url = liveWsUrl(this.apiUrl, this.podId, token);
      } catch (error) {
        this.failAll(
          error instanceof UnresolvableApiUrl ? error : new Error(
            `Datastore change stream: apiUrl "${this.apiUrl}" is not a valid URL`,
            { cause: error }
          )
        );
        return;
      }
      let ws;
      try {
        ws = new WebSocket(url);
      } catch (error) {
        for (const sub of this.subscriptions.values()) {
          (_b = (_a2 = sub.options).onError) == null ? void 0 : _b.call(
            _a2,
            error instanceof Error ? error : new Error(String(error))
          );
        }
        this.scheduleReconnect();
        return;
      }
      this.socket = ws;
      ws.onmessage = (event) => this.onMessage(event);
      ws.onclose = (event) => {
        if (this.socket === ws) this.onClose(event.code);
      };
      ws.onerror = () => {
      };
    }
    onMessage(event) {
      var _a2, _b, _c, _d, _e, _f;
      let frame;
      try {
        const parsed = JSON.parse(
          typeof event.data === "string" ? event.data : ""
        );
        if (!parsed || typeof parsed !== "object") return;
        frame = parsed;
      } catch {
        return;
      }
      if (frame.type === "ready") {
        this.ready = true;
        this.readyAt = Date.now();
        this.authRefreshed = false;
        for (const sub2 of this.subscriptions.values()) {
          sub2.cancelRetry();
          this.send(sub2.subscribeFrame());
        }
        this.startPing();
        return;
      }
      const sub = typeof frame.id === "string" ? this.subscriptions.get(frame.id) : void 0;
      if (!sub) return;
      const cursor = frameCursor(frame);
      switch (frame.type) {
        case "subscribed":
          sub.cursor = cursor != null ? cursor : sub.cursor;
          sub.retryAttempt = 0;
          sub.setStatus("open");
          if (sub.cursor) (_b = (_a2 = sub.options).onReady) == null ? void 0 : _b.call(_a2, { since: sub.cursor });
          return;
        case "changes": {
          sub.cursor = cursor != null ? cursor : sub.cursor;
          const changes = Array.isArray(frame.changes) ? frame.changes : [];
          for (const change of changes)
            sub.options.onChange(this.toFrame(change, sub.cursor));
          return;
        }
        case "resync":
          sub.cursor = cursor != null ? cursor : sub.cursor;
          (_e = (_d = sub.options).onResync) == null ? void 0 : _e.call(_d, {
            cursor: (_c = sub.cursor) != null ? _c : "",
            reason: typeof frame.reason === "string" ? frame.reason : "unknown"
          });
          return;
        case "error":
          if (frame.code === ERROR_UNAVAILABLE) {
            this.retrySubscribe(sub);
            return;
          }
          this.end(
            sub,
            `subscription refused (${String(frame.code)}): ${String((_f = frame.message) != null ? _f : "")}`
          );
          return;
        case "unsubscribed":
          if (frame.reason === "client") return;
          this.end(
            sub,
            `subscription ended by the server (${String(frame.reason)})`
          );
          return;
        default:
          return;
      }
    }
    toFrame(change, cursor) {
      var _a2;
      return {
        type: `datastore.record.${change.op}`,
        pod_id: this.podId,
        table_name: change.table,
        record_id: change.record_id,
        operation: change.op,
        payload: (_a2 = change.row) != null ? _a2 : {},
        cursor,
        stream_id: cursor
      };
    }
    /**
     * Re-send one subscription the server could not start just now, after its
     * own backoff, on the same socket. A reconnect in the meantime cancels the
     * timer: `ready` re-sends every subscription anyway.
     */
    retrySubscribe(sub) {
      sub.cancelRetry();
      const max = sub.options.maxRetries;
      if (max != null && sub.retryAttempt >= max) {
        this.end(sub, "max retry attempts reached (unavailable)");
        return;
      }
      sub.setStatus("reconnecting");
      const delay = reconnectDelayMs(sub.retryAttempt);
      sub.retryAttempt += 1;
      sub.retryTimer = setTimeout(() => {
        sub.retryTimer = null;
        if (this.closed || !this.ready || this.subscriptions.get(sub.id) !== sub)
          return;
        this.send(sub.subscribeFrame());
      }, delay);
    }
    end(sub, message) {
      var _a2, _b;
      sub.cancelRetry();
      this.subscriptions.delete(sub.id);
      sub.stopped = true;
      sub.setStatus("closed");
      (_b = (_a2 = sub.options).onError) == null ? void 0 : _b.call(_a2, new Error(`Datastore change stream: ${message}`));
      if (this.subscriptions.size === 0) this.dispose();
    }
    failAll(error) {
      var _a2, _b;
      for (const sub of [...this.subscriptions.values()]) {
        sub.cancelRetry();
        this.subscriptions.delete(sub.id);
        sub.stopped = true;
        sub.setStatus("closed");
        (_b = (_a2 = sub.options).onError) == null ? void 0 : _b.call(_a2, error);
      }
      this.dispose();
    }
    onClose(code) {
      this.socket = null;
      if (this.ready && Date.now() - this.readyAt >= STEADY_AFTER_MS)
        this.attempt = 0;
      this.ready = false;
      this.stopPing();
      for (const sub of this.subscriptions.values()) sub.cancelRetry();
      if (this.closed) return;
      if (this.subscriptions.size === 0) {
        this.dispose();
        return;
      }
      if (code === WS_UNAUTHENTICATED) {
        if (this.authRefreshed) {
          this.failAll(
            new Error(
              "Datastore change stream: session rejected after refresh"
            )
          );
          return;
        }
        this.authRefreshed = true;
        this.refreshing = true;
        this.auth.refreshAccessToken().then(
          (token) => {
            this.refreshing = false;
            this.renewedToken = token || null;
            this.scheduleReconnect({ renewed: true });
          },
          (error) => this.failAll(
            new Error(
              `Datastore change stream: session refresh failed (${error instanceof Error ? error.message : String(error)})`
            )
          )
        );
        return;
      }
      if (code === WS_FORBIDDEN) {
        this.failAll(
          new Error(
            "Datastore change stream: no access to this pod's changes"
          )
        );
        return;
      }
      if (code === WS_NOT_FOUND) {
        this.failAll(
          new Error("Datastore change stream: pod or table not found")
        );
        return;
      }
      this.scheduleReconnect();
    }
    /** `renewed`: with a token just renewed, which is one to try however few
     *  reconnects are allowed. */
    scheduleReconnect({ renewed = false } = {}) {
      var _a2, _b;
      if (this.closed) return;
      if (((_b = (_a2 = this.auth).getState) == null ? void 0 : _b.call(_a2).status) === "unauthenticated") {
        this.failAll(new Error("Datastore change stream: signed out"));
        return;
      }
      for (const sub of [...this.subscriptions.values()]) {
        const max = sub.options.maxRetries;
        if (!renewed && max != null && this.attempt >= max) {
          this.end(sub, "max reconnect attempts reached");
        }
      }
      if (this.closed || this.subscriptions.size === 0) return;
      for (const sub of this.subscriptions.values())
        sub.setStatus("reconnecting");
      const delay = reconnectDelayMs(this.attempt);
      this.attempt += 1;
      this.reconnectTimer = setTimeout(() => {
        this.reconnectTimer = null;
        void this.connect();
      }, delay);
    }
    startPing() {
      this.stopPing();
      this.pingTimer = setInterval(
        () => this.send('{"op":"ping"}'),
        PING_INTERVAL_MS
      );
    }
    stopPing() {
      if (this.pingTimer != null) clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
    dispose() {
      if (this.closed) return;
      this.closed = true;
      this.stopPing();
      for (const sub of this.subscriptions.values()) sub.cancelRetry();
      if (this.reconnectTimer != null) clearTimeout(this.reconnectTimer);
      if (this.idleTimer != null) clearTimeout(this.idleTimer);
      this.reconnectTimer = null;
      this.idleTimer = null;
      const socket = this.socket;
      this.socket = null;
      this.ready = false;
      if (socket) {
        try {
          socket.close(1e3, "client closed");
        } catch {
        }
      }
      this.onDispose(this);
    }
  };
  var connections = /* @__PURE__ */ new WeakMap();
  function sharedConnection(apiUrl, auth, podId, useCookie) {
    let byKey = connections.get(auth);
    if (!byKey) {
      byKey = /* @__PURE__ */ new Map();
      connections.set(auth, byKey);
    }
    const key = `${apiUrl.replace(/\/$/, "")}|${podId}|${useCookie ? "cookie" : "token"}`;
    const existing = byKey.get(key);
    if (existing && !existing.isClosed) return existing;
    const map = byKey;
    const connection = new LiveConnection(
      apiUrl,
      auth,
      podId,
      useCookie,
      (gone) => {
        if (map.get(key) === gone) map.delete(key);
      }
    );
    map.set(key, connection);
    return connection;
  }
  function watchDatastoreChanges(apiUrl, auth, podId, options) {
    var _a2, _b;
    let subscription = null;
    let connection = null;
    let stopped = false;
    const close = () => {
      if (stopped) return;
      stopped = true;
      if (subscription && connection && !subscription.stopped) {
        subscription.stopped = true;
        connection.remove(subscription);
        subscription.setStatus("closed");
      }
    };
    if ((_a2 = options.signal) == null ? void 0 : _a2.aborted) {
      stopped = true;
    } else {
      (_b = options.signal) == null ? void 0 : _b.addEventListener("abort", close, { once: true });
      connection = sharedConnection(
        apiUrl,
        auth,
        podId,
        Boolean(options.useCookie)
      );
      subscription = connection.add(options);
    }
    return {
      close,
      get closed() {
        return stopped || Boolean(subscription == null ? void 0 : subscription.stopped);
      }
    };
  }

  // src/namespaces/datastore.ts
  var DatastoreNamespace = class {
    constructor(client, podId, apiUrl, auth) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
      __publicField(this, "apiUrl", apiUrl);
      __publicField(this, "auth", auth);
    }
    query(request2) {
      const payload = typeof request2 === "string" ? { query: request2 } : request2;
      return this.client.request(() => QueryService.queryExecute(this.podId(), payload));
    }
    /**
     * Stream live record changes (insert/update/delete) over a WebSocket.
     *
     * Returns a handle; call `handle.close()` (or abort `options.signal`) to stop.
     * RLS tables deliver only the caller's own rows; shared tables deliver all
     * members' changes. Reconnects automatically and resumes from the last change.
     */
    watchChanges(options) {
      return watchDatastoreChanges(this.apiUrl, this.auth, this.podId(), options);
    }
  };

  // src/openapi_client/services/HooksService.ts
  var HooksService = class {
    /**
     * List Hooks
     * The pod's hooks on tables the caller can read.
     * @param podId
     * @returns HooksResponse Successful Response
     * @throws ApiError
     */
    static hookList(podId) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/hooks",
        path: {
          "pod_id": podId
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Make A Hook
     * Make an address a service outside the pod -- a form tool, Zapier, Make -- can post JSON to. Each delivery adds a row to the table, as the member making the hook, who must be able to change the table. The response carries the secret and the address; neither is shown again.
     * @param podId
     * @param requestBody
     * @returns IssuedHookResponse Successful Response
     * @throws ApiError
     */
    static hookCreate(podId, requestBody) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/hooks",
        path: {
          "pod_id": podId
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Delete A Hook
     * @param podId
     * @param name
     * @returns void
     * @throws ApiError
     */
    static hookDelete(podId, name) {
      return request(OpenAPI, {
        method: "DELETE",
        url: "/pods/{pod_id}/datastore/hooks/{name}",
        path: {
          "pod_id": podId,
          "name": name
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Get A Hook
     * @param podId
     * @param name
     * @returns HookResponse Successful Response
     * @throws ApiError
     */
    static hookGet(podId, name) {
      return request(OpenAPI, {
        method: "GET",
        url: "/pods/{pod_id}/datastore/hooks/{name}",
        path: {
          "pod_id": podId,
          "name": name
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Change A Hook
     * Switch a hook on or off, or change what a delivery becomes.
     * @param podId
     * @param name
     * @param requestBody
     * @returns HookResponse Successful Response
     * @throws ApiError
     */
    static hookUpdate(podId, name, requestBody) {
      return request(OpenAPI, {
        method: "PATCH",
        url: "/pods/{pod_id}/datastore/hooks/{name}",
        path: {
          "pod_id": podId,
          "name": name
        },
        body: requestBody,
        mediaType: "application/json",
        errors: {
          422: `Validation Error`
        }
      });
    }
    /**
     * Give A Hook A New Secret
     * The old address stops working at once. The response carries the new secret and address; neither is shown again.
     * @param podId
     * @param name
     * @returns IssuedHookResponse Successful Response
     * @throws ApiError
     */
    static hookRotate(podId, name) {
      return request(OpenAPI, {
        method: "POST",
        url: "/pods/{pod_id}/datastore/hooks/{name}/rotate",
        path: {
          "pod_id": podId,
          "name": name
        },
        errors: {
          422: `Validation Error`
        }
      });
    }
  };

  // src/namespaces/hooks.ts
  var HooksNamespace = class {
    constructor(client, podId) {
      __publicField(this, "client", client);
      __publicField(this, "podId", podId);
    }
    list() {
      return this.client.request(() => HooksService.hookList(this.podId()));
    }
    get(name) {
      return this.client.request(() => HooksService.hookGet(this.podId(), name));
    }
    create(name, table, options = {}) {
      return this.client.request(
        () => HooksService.hookCreate(this.podId(), {
          name,
          table,
          ...options.fields !== void 0 ? { fields: options.fields } : {}
        })
      );
    }
    /**
     * Switch a hook on or off, or change its mapping. `fields: null` goes back
     * to keeping the whole body in `payload`; leaving `fields` out keeps it.
     */
    update(name, changes) {
      const body = {};
      if (changes.enabled !== void 0) body.enabled = changes.enabled;
      if (changes.fields !== void 0) body.fields = changes.fields;
      return this.client.request(() => HooksService.hookUpdate(this.podId(), name, body));
    }
    /** A new secret and address; the old address stops working at once. */
    rotate(name) {
      return this.client.request(() => HooksService.hookRotate(this.podId(), name));
    }
    delete(name) {
      return this.client.request(() => HooksService.hookDelete(this.podId(), name));
    }
  };

  // src/client.ts
  var LemmaClient = class _LemmaClient {
    constructor(overrides = {}, internalOptions = {}) {
      __publicField(this, "_config");
      __publicField(this, "_podId");
      __publicField(this, "_currentPodId");
      /** Auth manager — subscribe to auth state, check auth, redirect to auth. */
      __publicField(this, "auth");
      __publicField(this, "_http");
      __publicField(this, "_generated");
      // Namespaces
      __publicField(this, "tables");
      __publicField(this, "records");
      __publicField(this, "files");
      __publicField(this, "functions");
      __publicField(this, "agents");
      __publicField(this, "agentRuntime");
      __publicField(this, "agentHost");
      __publicField(this, "conversations");
      __publicField(this, "workflows");
      __publicField(this, "apps");
      __publicField(this, "widgets");
      /** The computers a person and their pods run commands, files and a browser on. */
      __publicField(this, "machines");
      __publicField(this, "webLogins");
      __publicField(this, "connectors");
      __publicField(this, "resourceAccess");
      __publicField(this, "schedules");
      __publicField(this, "calls");
      __publicField(this, "decisions");
      __publicField(this, "datastore");
      /** Addresses a service outside the pod posts JSON to, each delivery a row. */
      __publicField(this, "hooks");
      /** Alias of {@link datastore}, matching the Python SDK's `pod.queries`. */
      __publicField(this, "queries");
      __publicField(this, "users");
      __publicField(this, "icons");
      __publicField(this, "pods");
      __publicField(this, "podMembers");
      __publicField(this, "podPermissions");
      __publicField(this, "podJoinRequests");
      __publicField(this, "podRoles");
      __publicField(this, "organizations");
      __publicField(this, "podSurfaces");
      /** The WhatsApp, Telegram and Slack groups a pod's bots are in. */
      /** The other pods a pod can ask, and the pods connected to ask it. */
      __publicField(this, "podLinks");
      __publicField(this, "channels");
      __publicField(this, "contacts");
      /** The caller's own surfaces across all pods (grouped by platform). */
      __publicField(this, "userSurfaces");
      var _a2;
      this._config = resolveConfig(overrides);
      this._currentPodId = this._config.podId;
      this._podId = this._config.podId;
      this.auth = (_a2 = internalOptions.authManager) != null ? _a2 : new AuthManager(this._config.apiUrl, this._config.authUrl, this._config.token, this._config.tokenSource);
      this._http = new HttpClient(this._config.apiUrl, this.auth, {
        timeoutMs: this._config.timeoutMs,
        maxRetries: this._config.maxRetries,
        client: this._config.client,
        appId: this._config.appId
      });
      this._generated = new GeneratedClientAdapter(this._config.apiUrl, this.auth, {
        maxRetries: this._config.maxRetries,
        timeoutMs: this._config.timeoutMs,
        client: this._config.client
      });
      const podIdFn = () => {
        if (!this._currentPodId) {
          throw new Error(
            "pod_id is required. Pass podId in the constructor or call client.setPodId(id)."
          );
        }
        return this._currentPodId;
      };
      this.tables = new TablesNamespace(this._generated, podIdFn);
      this.records = new RecordsNamespace(this._generated, podIdFn);
      this.files = new FilesNamespace(this._generated, this._http, podIdFn);
      this.functions = new FunctionsNamespace(this._generated, podIdFn);
      this.agents = new AgentsNamespace(this._generated, podIdFn, () => this.conversations);
      this.agentRuntime = new AgentRuntimeNamespace(this._generated);
      this.agentHost = new AgentHostNamespace(this._generated);
      this.conversations = new ConversationsNamespace(this._http, podIdFn);
      this.workflows = new WorkflowsNamespace(this._generated, this._http, podIdFn);
      this.apps = new AppsNamespace(this._generated, this._http, podIdFn);
      this.widgets = new WidgetsNamespace(this._http, podIdFn);
      this.machines = new MachinesNamespace(this._http, {
        bearerToken: () => this.auth.getBearerToken(),
        podId: () => this._currentPodId
      });
      this.webLogins = new WebLoginsNamespace(this._http);
      this.connectors = new ConnectorsNamespace(this._generated, this._http, podIdFn);
      this.resourceAccess = new ResourceAccessNamespace(this._generated, podIdFn);
      this.schedules = new SchedulesNamespace(this._generated, podIdFn);
      this.calls = new CallsNamespace(this._generated, podIdFn);
      this.decisions = new DecisionsNamespace(this._generated, podIdFn);
      this.datastore = new DatastoreNamespace(
        this._generated,
        podIdFn,
        this._config.apiUrl,
        this.auth
      );
      this.queries = this.datastore;
      this.hooks = new HooksNamespace(this._generated, podIdFn);
      this.users = new UsersNamespace(this._generated, this.auth);
      this.icons = new IconsNamespace(this._generated);
      this.pods = new PodsNamespace(this._generated, this._http);
      this.podMembers = new PodMembersNamespace(this._generated);
      this.podPermissions = new PodPermissionsNamespace(this._generated, this._http, podIdFn);
      this.podJoinRequests = new PodJoinRequestsNamespace(this._generated);
      this.podRoles = new PodRolesNamespace(this._generated, podIdFn);
      this.organizations = new OrganizationsNamespace(this._generated, this._http);
      this.podSurfaces = new PodSurfacesNamespace(this._generated);
      this.podLinks = new PodLinksNamespace(this._generated);
      this.channels = new ChannelsNamespace(this._generated, this._http);
      this.contacts = new ContactsNamespace(this._generated);
      this.userSurfaces = new UserSurfacesNamespace(this._generated);
    }
    /** Change the active pod ID for subsequent calls. */
    setPodId(podId) {
      this._currentPodId = podId;
    }
    /** Return a new client scoped to a specific pod, sharing auth state. */
    withPod(podId) {
      return new _LemmaClient({ ...this._config, podId }, { authManager: this.auth });
    }
    get podId() {
      return this._currentPodId;
    }
    get apiUrl() {
      return this._config.apiUrl;
    }
    get authUrl() {
      return this._config.authUrl;
    }
    get app() {
      return this._config.app;
    }
    /**
     * A web widget this page may embed, as the app host named it: the one called
     * `name`, or with no name the first. Like `app`, it describes the page, not
     * whichever pod the client is pointed at. Undefined when the host named none
     * -- outside a hosted app, while the deployment's public web is off, or when
     * no switched-on widget of the app's pod allows the app's address.
     */
    webWidget(name) {
      var _a2;
      const widgets = (_a2 = this._config.webWidgets) != null ? _a2 : [];
      return name === void 0 ? widgets[0] : widgets.find((widget) => widget.name === name);
    }
    /**
     * Initialize the client by checking auth state.
     * Call this once on app startup (or let AuthGuard handle it).
     */
    async initialize() {
      return this.auth.checkAuth();
    }
    /** Raw HTTP request — escape hatch for operations not covered by namespaces. */
    request(method, path, options) {
      return this._http.request(method, path, options);
    }
    /**
     * Raw streaming request — escape hatch for `text/event-stream` (SSE) endpoints
     * not covered by a namespace. Returns the response body; pair with `readSSE`.
     */
    stream(path, options) {
      return this._http.stream(path, options);
    }
    /**
     * `stream`, returning the whole `Response` so its status and headers can be
     * read — e.g. whether a ranged read came back 206 or the server ignored the
     * `Range` and sent the file from the start.
     */
    streamResponse(path, options) {
      return this._http.streamResponse(path, options);
    }
  };

  // src/app-access.ts
  var import_browser_tabs_lock = __toESM(require_browser_tabs_lock(), 1);
  var COPY = {
    checking: { title: "Opening this app", message: "Checking that it\u2019s shared with you." },
    "signed-out": { title: "Sign in to open this app", message: "This app is private. Sign in with the Lemma account it\u2019s shared with, and you\u2019ll come straight back here." },
    denied: { title: "This app isn\u2019t shared with you", message: "You\u2019re signed in, but this account can\u2019t open it. Ask the person who shared the link to give you access." },
    // An agent's browser. Its person can usually open the app, so "not shared
    // with you" sent people hunting for a sharing problem that wasn't there.
    "agent-denied": { title: "This agent can\u2019t open this app", message: "An agent opens only apps in the pod it\u2019s working in, and only ones it\u2019s been given access to. Your own access is unchanged." },
    unavailable: { title: "We couldn\u2019t check your access", message: "Something went wrong on our side. Try again in a moment." },
    blocked: { title: "Your browser blocked app access", message: "Allow cookies for this site, then try again." }
  };
  var AGENT_REFUSED = "APP_ACCESS_AGENT_REFUSED";
  var TIMEOUT_MS = 1e4;
  var MAX_REFRESHES = 2;
  function deadline() {
    const controller = new AbortController();
    setTimeout(() => controller.abort(new Error("No answer in time")), TIMEOUT_MS);
    return controller.signal;
  }
  var RefreshFailed = class extends Error {
    constructor(status) {
      super(`Session refresh failed (${status})`);
      __publicField(this, "status", status);
    }
  };
  function hasCookie2(name) {
    return document.cookie.split(";").some((part) => part.trim().startsWith(`${name}=`));
  }
  var Refusal = class extends Error {
    constructor(status, code) {
      super(`The API answered ${status}`);
      __publicField(this, "status", status);
      __publicField(this, "code", code);
    }
  };
  function failureKind(error) {
    if (error instanceof HostRefusedError) return "denied";
    if (error instanceof Refusal && error.status === 401) return "signed-out";
    if (error instanceof Refusal && error.code === AGENT_REFUSED) return "agent-denied";
    if (error instanceof Refusal && (error.status === 403 || error.status === 404)) return "denied";
    return "unavailable";
  }
  function signInUrlForApp(authUrl, redirectUri) {
    const url = new URL(authUrl);
    if (url.pathname === "/") url.pathname = "/auth";
    url.searchParams.set("redirect_uri", redirectUri);
    return url.toString();
  }
  function apiPath(options, path) {
    return `${options.apiUrl.replace(/\/+$/, "")}${path}`;
  }
  async function refreshMainSession(options, seen) {
    const signal = deadline();
    const release = await takeRefreshLock(signal);
    if (!release) return false;
    try {
      if (refreshGeneration() !== seen) return true;
      const refreshed = await postRefresh(options, signal);
      if (refreshed) markRefreshed();
      return refreshed;
    } finally {
      await untilAborted(release(), signal).catch(() => void 0);
    }
  }
  function untilAborted(work, signal) {
    if (signal.aborted) return Promise.reject(signal.reason);
    return new Promise((resolve2, reject) => {
      const abort = () => reject(signal.reason);
      signal.addEventListener("abort", abort, { once: true });
      work.then(
        (value) => {
          signal.removeEventListener("abort", abort);
          resolve2(value);
        },
        (error) => {
          signal.removeEventListener("abort", abort);
          reject(error);
        }
      );
    });
  }
  async function takeRefreshLock(signal) {
    const lock = new TabsLock();
    try {
      for (; ; ) {
        const attempt = lock.acquireLock(REFRESH_LOCK, 1e3);
        const acquired = await untilAborted(attempt, signal).catch((error) => {
          if (signal.aborted) void attempt.then((late) => late ? lock.releaseLock(REFRESH_LOCK) : void 0, () => void 0);
          throw error;
        });
        if (acquired) return () => lock.releaseLock(REFRESH_LOCK);
        if (signal.aborted) throw signal.reason;
      }
    } catch (error) {
      if (signal.aborted) throw error;
    }
    return takeWebLock(signal);
  }
  function takeWebLock(signal) {
    const locks = typeof navigator === "undefined" ? void 0 : navigator.locks;
    if (!locks) return Promise.resolve(null);
    return new Promise((resolve2, reject) => {
      locks.request(REFRESH_LOCK, { signal }, () => new Promise((done) => {
        resolve2(async () => done());
      })).catch(reject);
    });
  }
  var REFRESH_LOCK = "REFRESH_TOKEN_USE";
  var _a;
  var TabsLock = (_a = import_browser_tabs_lock.default.default) != null ? _a : import_browser_tabs_lock.default;
  var REFRESH_GENERATION = "lemma:app-access:session-refresh-generation";
  function refreshGeneration() {
    try {
      return Number(window.localStorage.getItem(REFRESH_GENERATION)) || 0;
    } catch {
      return 0;
    }
  }
  function markRefreshed() {
    try {
      window.localStorage.setItem(REFRESH_GENERATION, String(refreshGeneration() + 1));
    } catch {
    }
  }
  async function postRefresh(options, signal) {
    const response = await fetch(apiPath(options, "/st/auth/session/refresh"), {
      method: "POST",
      credentials: "include",
      // `rid` is the custom header SuperTokens' anti-CSRF check looks for, and
      // `st-auth-mode` keeps the new tokens in cookies rather than headers.
      headers: { rid: "session", "st-auth-mode": "cookie" },
      signal
    });
    if (response.ok) {
      if (!hasCookie2("sFrontToken")) forgetSessionMarkers();
      return true;
    }
    if (response.status !== 401) throw new RefreshFailed(response.status);
    forgetSessionMarkers();
    return false;
  }
  var SESSION_MARKERS = ["sFrontToken", "st-last-access-token-update", "sAntiCsrf"];
  function forgetSessionMarkers() {
    const labels = window.location.hostname.split(".");
    const domains = labels.slice(1, -1).map((_, index) => labels.slice(index + 1).join("."));
    const secure = window.location.protocol === "https:" ? "; secure" : "";
    for (const name of SESSION_MARKERS) {
      const expired = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/${secure}`;
      document.cookie = expired;
      for (const domain of domains) document.cookie = `${expired}; domain=${domain}`;
    }
  }
  async function requestTicket(options) {
    for (let refreshes = 0; ; refreshes += 1) {
      const seen = refreshGeneration();
      const response = await fetch(apiPath(options, "/apps/access/tickets"), {
        method: "POST",
        credentials: "include",
        headers: { Accept: "application/json", rid: "session" },
        cache: "no-store",
        signal: deadline()
      });
      if (response.ok) return await response.json();
      const code = await response.json().then(
        (body) => body && typeof body === "object" && typeof body.code === "string" ? body.code : void 0,
        () => void 0
      );
      const refusal = new Refusal(response.status, code);
      if (response.status !== 401 || refreshes >= MAX_REFRESHES || !await refreshMainSession(options, seen)) throw refusal;
    }
  }
  async function redeem(ticket, embedded) {
    const body = embedded ? { ticket, embedded: true } : { ticket };
    const response = await fetch("/_lemma/app-access/redeem", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
      signal: deadline()
    });
    if (!response.ok) throw new Error("App access could not be established");
  }
  async function startAppAccess(options) {
    const title = document.getElementById("app-access-title");
    const status = document.getElementById("app-access-status");
    const signIn = document.getElementById("app-access-sign-in");
    const retry = document.getElementById("app-access-retry");
    const home = document.getElementById("app-access-home");
    const host = document.getElementById("app-access-host");
    if (!status || !signIn || !retry) return;
    if (host) host.textContent = window.location.host;
    const show = (state) => {
      document.body.dataset.state = state;
      if (title) title.textContent = COPY[state].title;
      status.textContent = COPY[state].message;
      retry.hidden = state !== "unavailable" && state !== "blocked";
      signIn.hidden = state !== "signed-out";
      if (home) {
        home.hidden = state !== "denied";
        if (options.homeUrl) home.href = options.homeUrl;
      }
      if (state === "signed-out") {
        signIn.href = signInUrlForApp(options.authUrl, window.location.href);
        signIn.target = window.parent === window ? "_self" : "_top";
        signIn.focus();
      }
    };
    retry.onclick = () => {
      void startAppAccess(options);
    };
    show("checking");
    try {
      const embedded = isEmbeddedInHost();
      const ticket = embedded ? await askHostForAppAccess() : (await requestTicket(options)).ticket;
      await redeem(ticket, embedded);
      const verified = await fetch("/", { credentials: "same-origin", cache: "no-store", headers: { Accept: "application/octet-stream" }, signal: deadline() });
      if (verified.status === 401) {
        show("blocked");
        return;
      }
      if (!verified.ok) {
        show("unavailable");
        return;
      }
      window.location.reload();
    } catch (error) {
      show(failureKind(error));
    }
  }

  // src/browser-theme.ts
  var LEMMA_APP_THEME_MESSAGE_TYPE = "lemma-app-theme";
  var LEMMA_THEME_EVENT = "lemma:theme";
  var currentHostTheme = null;
  function isHostThemeMessage(value) {
    if (!value || typeof value !== "object") return false;
    const candidate = value;
    return candidate.type === LEMMA_APP_THEME_MESSAGE_TYPE && (candidate.theme === "light" || candidate.theme === "dark") && Boolean(candidate.tokens && typeof candidate.tokens === "object");
  }
  function applyLemmaHostTheme(message) {
    if (typeof document === "undefined") return;
    const root = document.documentElement;
    Object.entries(message.tokens).forEach(([name, value]) => {
      if (!name.startsWith("--lemma-app-") || typeof value !== "string" || value.length > 512) return;
      root.style.setProperty(name, value);
    });
    root.dataset.lemmaTheme = message.theme;
    root.dataset.lemmaDensity = message.density || "compact";
    root.classList.toggle("dark", message.theme === "dark");
    root.style.colorScheme = message.theme;
    currentHostTheme = message;
    if (typeof window !== "undefined" && typeof CustomEvent !== "undefined") {
      window.dispatchEvent(new CustomEvent(LEMMA_THEME_EVENT, { detail: message }));
    }
  }
  function getLemmaHostTheme() {
    return currentHostTheme;
  }
  function subscribeLemmaHostTheme(listener) {
    if (typeof window === "undefined") return () => void 0;
    const handleTheme = (event) => {
      listener(event.detail);
    };
    window.addEventListener(LEMMA_THEME_EVENT, handleTheme);
    if (currentHostTheme) listener(currentHostTheme);
    return () => window.removeEventListener(LEMMA_THEME_EVENT, handleTheme);
  }
  if (typeof window !== "undefined" && window.parent !== window) {
    window.addEventListener("message", (event) => {
      if (event.source !== window.parent || !isHostThemeMessage(event.data)) return;
      applyLemmaHostTheme(event.data);
    });
  }

  // src/browser-compose.ts
  var LEMMA_COMPOSE_MESSAGE_TYPE = "lemma-compose";
  var LEMMA_COMPOSE_RESULT_MESSAGE_TYPE = "lemma-compose-result";
  var ACKNOWLEDGEMENT_TIMEOUT_MS = 1500;
  function isAcknowledgement(value, id) {
    if (!value || typeof value !== "object") return false;
    const candidate = value;
    return candidate.type === LEMMA_COMPOSE_RESULT_MESSAGE_TYPE && candidate.id === id;
  }
  function canComposeInConversation() {
    return typeof window !== "undefined" && window.parent !== window;
  }
  function composeInConversation(text, options = {}) {
    const body = typeof text === "string" ? text.trim() : "";
    if (!body || !canComposeInConversation()) return Promise.resolve(false);
    const id = `compose-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    const message = {
      type: LEMMA_COMPOSE_MESSAGE_TYPE,
      id,
      text: body,
      newConversation: options.newConversation === true
    };
    return new Promise((resolve2) => {
      let settled = false;
      const finish = (took) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        window.removeEventListener("message", hear);
        resolve2(took);
      };
      const hear = (event) => {
        if (event.source !== window.parent || !isAcknowledgement(event.data, id)) return;
        finish(true);
      };
      const timer = window.setTimeout(() => finish(false), ACKNOWLEDGEMENT_TIMEOUT_MS);
      window.addEventListener("message", hear);
      try {
        window.parent.postMessage(message, "*");
      } catch {
        finish(false);
      }
    });
  }

  // src/browser.ts
  if (typeof globalThis !== "undefined") {
    const scope = globalThis;
    const surface = {
      startAppAccess,
      LemmaClient,
      AuthManager,
      buildAuthUrl,
      buildFederatedLogoutUrl,
      clearTestingToken,
      getTestingToken,
      resolveSafeRedirectUri,
      setTestingToken,
      ApiError,
      ConnectionRequiredError,
      isConnectionRequiredError,
      POD_DEFAULT_AGENT_SELECTOR,
      LEMMA_APP_THEME_MESSAGE_TYPE,
      LEMMA_THEME_EVENT,
      applyLemmaHostTheme,
      getLemmaHostTheme,
      subscribeLemmaHostTheme,
      LEMMA_COMPOSE_MESSAGE_TYPE,
      LEMMA_COMPOSE_RESULT_MESSAGE_TYPE,
      canComposeInConversation,
      composeInConversation,
      LEMMA_LOCATION_MESSAGE_TYPE,
      LEMMA_OPEN_MESSAGE_TYPE,
      LEMMA_OPEN_RESULT_MESSAGE_TYPE,
      currentAppPath,
      isFramedByHost,
      moveAppTo,
      openApp,
      watchAppPath,
      isEmbeddedInHost
    };
    if (!scope.LemmaClient) {
      scope.LemmaClient = surface;
    }
    if (!scope.Lemma) {
      scope.Lemma = surface;
    }
  }
  return __toCommonJS(browser_exports);
})();
