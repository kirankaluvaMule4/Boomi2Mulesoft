# Boomi to Mule 4 Migration – Complete Development Reference

**Based on:** Real Boomi Component XMLs – `ApexSummitAIBusinessGroup` and `ApexSummitAICompany`  
**Format:** Every finding is grounded in actual tags, XPath, and attribute values seen in those XMLs.  
**Purpose:** Developer reference for implementing the 10 migration areas in the tool.

---

## Structure of a Boomi Component XML (recap)

Every Boomi process file is a `<Component type="process">` with these main sections:

```
<Component type="process" name="..." componentId="...">
  <bns:object>
    <process ...>
      <shapes>
        <shape shapetype="..." name="...">
          <configuration>...</configuration>
          <dragpoints>
            <dragpoint toShape="..." .../>
          </dragpoints>
        </shape>
        ...
      </shapes>
    </process>
  </bns:object>
  <bns:processOverrides>
    <Overrides>
      <Connections>
        <ConnectionOverride id="...">
          <field id="..." xpath="..."/>
        </ConnectionOverride>
      </Connections>
      <DefinedProcessPropertyOverrides>
        <OverrideableDefinedProcessPropertyComponent>
          <OverrideableDefinedProcessPropertyValue name="..." key="..." overrideable="..."/>
        </OverrideableDefinedProcessPropertyComponent>
      </DefinedProcessPropertyOverrides>
      <CrossReferenceOverrides>
        <CrossReferenceOverride id="..." name="..."/>
      </CrossReferenceOverrides>
    </Overrides>
  </bns:processOverrides>
</Component>
```

---

## 1. Identifying Dependencies for Mule `pom.xml`

### Source of Truth in Boomi XML

Dependencies are **not** a single XML tag in Boomi. They are derived from **connector types actually used** in the process shapes and confirmed by the **ConnectionOverride** section.

### Step 1 – Scan all connectoraction shapes

XPath to collect all connector types across all process files in the ZIP:

```xpath
//shape[@shapetype='connectoraction']/configuration/connectoraction/@connectorType
```

**Evidence from sample files:**

| File | connectorType values found |
|------|---------------------------|
| ApexSummitAIBusinessGroup | `http`, `sftp` |
| ApexSummitAICompany | `http`, `sftp` |

In the XML:
```xml
<!-- ApexSummitAIBusinessGroup shape6 -->
<connectoraction actionType="Send" connectorType="http" connectionId="6f6f1934-3be7-4f83-9ca0-4aef756b885f" .../>

<!-- ApexSummitAIBusinessGroup shape53 -->
<connectoraction actionType="Send" connectorType="sftp" connectionId="c58f0c18-e9a3-4360-8687-37c15d4d750b" .../>
```

### Step 2 – Cross-check ConnectionOverride section

```xpath
//bns:processOverrides//ConnectionOverride/@id
```

Each `ConnectionOverride` `@id` matches a `connectionId` from a connector shape. The child `<field>` elements reveal the config type (e.g. `xpath="HttpSettings/@url"`, `xpath="SFTPSettings/@host"`).

**Evidence:**
```xml
<ConnectionOverride id="6f6f1934-3be7-4f83-9ca0-4aef756b885f">
  <field id="url" xpath="HttpSettings/@url"/>
  <field id="useBasicAuth" xpath="HttpSettings/@useBasicAuth"/>
  <field id="clientId" xpath="HttpSettings/OAuth2Settings/credentials/@clientId"/>
  ...
</ConnectionOverride>

<ConnectionOverride id="c58f0c18-e9a3-4360-8687-37c15d4d750b">
  <field id="host" xpath="SFTPSettings/@host"/>
  <field id="port" xpath="SFTPSettings/@port"/>
  ...
</ConnectionOverride>
```

### Step 3 – Map to Mule 4 `pom.xml` dependencies

| Boomi `connectorType` | ConnectionOverride xpath hint | Mule 4 `artifactId` | `groupId` |
|----------------------|-------------------------------|---------------------|-----------|
| `http` | `HttpSettings/@url` | `mule-http-connector` | `org.mule.connectors` |
| `sftp` | `SFTPSettings/@host` | `mule-sftp-connector` | `org.mule.connectors` |
| `mail` | `MailSettings/@host` | `mule-email-connector` | `org.mule.connectors` |
| `database` | `DatabaseSettings/@*` | `mule-db-connector` | `org.mule.connectors` |
| `jms` | `JmsSettings/@*` | `mule-jms-connector` | `org.mule.connectors` |
| `salesforce` | `SalesforceSettings/@*` | `mule-salesforce-connector` | `com.mulesoft.connectors` |
| `wss` | `WSSSettings/@*` | `mule-websockets-connector` | `com.mulesoft.connectors` |

**Implementation rule:** Collect all unique `connectorType` values across every process XML, deduplicate, look up in this table, and emit one `<dependency>` block per unique connector.

---

## 2. Flow-Level Connector Dependency Identification

### Algorithm

1. Parse each `<shape shapetype="start">` and read its `<dragpoints/dragpoint/@toShape>` to find the first real shape.
2. Walk the chain following `dragpoint/@toShape` until you reach a `shapetype="stop"` or a shape with no outgoing dragpoint.
3. For each shape in the chain, check `shapetype`:
   - `connectoraction` → read `connectorType` and `actionType`.
   - `processroute` → recurse into referenced process (subprocess) if present in ZIP.
4. Collect `{ connectorType, actionType, connectionId }` per shape.

### Evidence from XML – flow reconstruction

**ApexSummitAIBusinessGroup – main flow (branch 1):**
```
start(shape1) → documentproperties(shape34) → branch(shape37)
  → catcherrors(shape3) → branch(shape2)
    Branch 1 → message(shape35) → documentproperties(shape36)
               → connectoraction[http,Send](shape6)        ← HTTP Send
               → documentproperties(shape68) → notify(shape7) → stop(shape9)
    Branch 2 → documentproperties(shape14) → connectoraction[http,Get](shape13)  ← HTTP Get
    Branch 5 → doccacheretrieve(shape55) → dataprocess(shape54)
               → documentproperties(shape57) → connectoraction[sftp,Send](shape53) ← SFTP Send
```

### Key XPath

```xpath
/* Per shape in flow order */
shape[@shapetype='connectoraction']/configuration/connectoraction/@connectorType
shape[@shapetype='connectoraction']/configuration/connectoraction/@actionType
shape[@shapetype='connectoraction']/configuration/connectoraction/@connectionId

/* For subprocess connectors */
shape[@shapetype='processroute']/configuration/processroutecall/@processRouteName
```

### Output structure (per process)

```python
{
  "processName": "ApexSummitAIBusinessGroup",
  "connectors": [
    {"connectorType": "http", "actionType": "Send", "connectionId": "6f6f1934-..."},
    {"connectorType": "http", "actionType": "Get",  "connectionId": "6f6f1934-..."},
    {"connectorType": "sftp", "actionType": "Send", "connectionId": "c58f0c18-..."}
  ]
}
```

This output feeds **section 1** (POM) and **section 3** (global config).

---

## 3. Mule Global Config (`config.xml`) – HTTP, Database, JMS, SFTP

### Source in Boomi: ConnectionOverride

Every `ConnectionOverride` in `bns:processOverrides` describes one logical connection. The child `<field>` elements, specifically their `@xpath`, tell you **what type of connection** it is and **what config parameters** it has.

### Evidence – HTTP connection

```xml
<ConnectionOverride id="6f6f1934-3be7-4f83-9ca0-4aef756b885f">
  <field id="url"          xpath="HttpSettings/@url"/>
  <field id="connectTimeout" xpath="HttpSettings/@connectTimeout"/>
  <field id="readTimeout"  xpath="HttpSettings/@readTimeout"/>
  <field id="useBasicAuth" xpath="HttpSettings/@useBasicAuth"/>
  <field id="user"         xpath="HttpSettings/AuthSettings/@user"/>
  <field id="password"     xpath="HttpSettings/AuthSettings/@password"/>
  <field id="clientId"     xpath="HttpSettings/OAuth2Settings/credentials/@clientId"/>
  <field id="clientSecret" xpath="HttpSettings/OAuth2Settings/credentials/@clientSecret"/>
  <field id="authTokenURL2" xpath="HttpSettings/OAuth2Settings/authorizationTokenEndpoint/@url"/>
  <field id="accessTokenURL2" xpath="HttpSettings/OAuth2Settings/accessTokenEndpoint/@url"/>
</ConnectionOverride>
```

→ Generates Mule `http:request-config` (for outbound) or `http:listener-config` (for inbound):

```xml
<http:request-config name="http-config-6f6f1934" basePath="/">
  <http:request-connection host="${http.host}" port="${http.port}"
      protocol="HTTPS"/>
</http:request-config>
```

### Evidence – SFTP connection

```xml
<ConnectionOverride id="c58f0c18-e9a3-4360-8687-37c15d4d750b">
  <field id="host"     xpath="SFTPSettings/@host"/>
  <field id="port"     xpath="SFTPSettings/@port"/>
  <field id="user"     xpath="SFTPSettings/AuthSettings/@user"/>
  <field id="password" xpath="SFTPSettings/AuthSettings/@password"/>
  <field id="sshkeyauth"  xpath="SFTPSettings/SSHOptions/@sshkeyauth"/>
  <field id="sshkeypath"  xpath="SFTPSettings/SSHOptions/@sshkeypath"/>
</ConnectionOverride>
```

→ Generates Mule `sftp:config`:

```xml
<sftp:config name="sftp-config-c58f0c18">
  <sftp:connection host="${sftp.host}" port="${sftp.port}"
      username="${sftp.user}" password="${sftp.password}"/>
</sftp:config>
```

### Config type detection rule

Parse `ConnectionOverride/field/@xpath` prefix:
- `HttpSettings` → HTTP config
- `SFTPSettings` → SFTP config
- `MailSettings` → SMTP/Email config
- `DatabaseSettings` → DB config
- `JmsSettings` → JMS config

Use connection ID (from connectoraction) to match the same ConnectionOverride and generate the right config block.

---

## 4. Variables for Mule YAML / Application Properties

### Two sources in Boomi

#### Source A – OverrideableDefinedProcessPropertyValue (global / cross-process)

```xpath
//DefinedProcessPropertyOverrides//OverrideableDefinedProcessPropertyValue/@name
//DefinedProcessPropertyOverrides//OverrideableDefinedProcessPropertyValue/@overrideable
```

**Evidence (both files share the same `componentId="bdb37b6d-21cb-4fb0-8a97-84b0b04e2395"` component called `CommonProps`):**

```xml
<OverrideableDefinedProcessPropertyValue name="ApexSummitAI_APIKEY"  overrideable="true"/>
<OverrideableDefinedProcessPropertyValue name="ApexSummitAI_BaseURL" overrideable="true"/>
<OverrideableDefinedProcessPropertyValue name="ENV_TYPE"             overrideable="false"/>
<OverrideableDefinedProcessPropertyValue name="FromEmail"            overrideable="false"/>
<OverrideableDefinedProcessPropertyValue name="BoomiBaseURL"         overrideable="false"/>
<OverrideableDefinedProcessPropertyValue name="SummitAI_APIKEY"      overrideable="false"/>
<!-- ...more -->
```

Rule: `overrideable="true"` → definitely add to YAML; `overrideable="false"` → consider as constant or also add with placeholder.

#### Source B – documentproperty in shapes (process-level runtime vars)

```xpath
//documentproperty[@propertyId[starts-with(., 'process.')]]/@propertyId
```

**Evidence from shape34 (first shape after start in both files):**

```xml
<documentproperty propertyId="process.DPP_ProcessName"  .../>
<documentproperty propertyId="process.DPP_InstanceId"   .../>
<documentproperty propertyId="process.DPP_VarStatus"    .../>
```

Additional from flow:
```
process.DPP_JwtToken, process.DPP_TokenTime, process.DPP_ErrorMessage,
process.DPP_ErrorDescription, process.DPP_Status, process.DPP_NotificationRequired,
process.DPP_SummitBaseURL, process.DPP_BusinessGroup, process.DPP_Request,
process.DPP_Scenario, process.DPP_Response, process.DPP_CompanyNm
```

Rule: Strip `process.` prefix → variable name for Mule `vars.*`. These are **runtime flow variables**, NOT global properties.

#### Source C – dynamicdocument properties (document-scoped vars)

```xpath
//documentproperty[@propertyId[starts-with(., 'dynamicdocument.')]]/@propertyId
```

**Evidence:**
```
dynamicdocument.Authorization, dynamicdocument.DDP_ResourcePath,
dynamicdocument.DDP_AutoID, dynamicdocument.DDP_NextURL
```

Rule: Strip `dynamicdocument.` prefix → these are header/query/payload-path values in Mule; typically set via `set-variable` and used in HTTP headers.

### YAML output template

```yaml
# application.yaml - generated from OverrideableDefinedProcessPropertyValue
ApexSummitAI_APIKEY:   "${APEX_SUMMIT_AI_APIKEY}"
ApexSummitAI_BaseURL:  "${APEX_SUMMIT_AI_BASEURL}"
ENV_TYPE:              "${ENV_TYPE:DEV}"
FromEmail:             "${FROM_EMAIL}"
http.host:             "${HTTP_HOST}"
http.port:             "${HTTP_PORT:443}"
sftp.host:             "${SFTP_HOST}"
sftp.port:             "${SFTP_PORT:22}"
```

---

## 5. Tags to Identify for Creating DWLs

Every shape that **transforms, builds, or routes** data needs a DWL. These are the six shape types to target:

### 5a. `shapetype="message"` → DWL set-payload from template

**Tags to read:**
- `configuration/message/msgTxt` – the string template with `{0}`, `{1}` placeholders.
- `configuration/message/msgParameters/parametervalue` – each key maps to a data source.

**Evidence (ApexSummitAIBusinessGroup shape35):**
```xml
<message combined="false">
  <msgTxt>'{
    "ApiKey": "'{1}'",
    "authenticationType": "APIKEY"
}'</msgTxt>
  <msgParameters>
    <parametervalue key="0" valueType="definedparameter">
      <definedprocessparameter propertyLabel="ApexSummitAI_APIKEY"/>
    </parametervalue>
  </msgParameters>
</message>
```

→ DWL:
```dataweave
%dw 2.0
output application/json
---
{
  "ApiKey": p('ApexSummitAI_APIKEY'),
  "authenticationType": "APIKEY"
}
```

### 5b. `shapetype="map"` → DWL from external Map component

**Tags to read:**
- `configuration/map/@mapId` – UUID of the Map component.
- Locate the Map component XML in the ZIP (it has `type="map"`), then read its field mappings.

**Evidence (multiple map shapes):**
```xml
<map mapId="42828d24-8ee5-4ec5-9a34-c46462a13af0"/>
<map mapId="6089d6a3-f7fa-48aa-a2cd-f93e85bb1cf7"/>
<map mapId="386ab405-aabc-4ba6-ac56-969143fd971f"/>
<map mapId="5e150ee2-2461-4721-a0b0-5d383e991b0e"/>
```

Rule: For each `mapId`, look up the Map component XML in the ZIP (or folder); parse field mappings → generate DWL. If Map component is not in the export, emit stub DWL with TODO comment.

### 5c. `shapetype="dataprocess"` → DWL or script based on `processtype`

**Tags to read:**
- `configuration/dataprocess/step/@processtype` → determines step kind.
- Child element of `step` determines specifics.

| `processtype` | Child element | Mule equivalent |
|---------------|--------------|-----------------|
| `8` | `documentsplit` | DWL: `payload map` / `flatten` / foreach |
| `9` | `dataprocesscombine` | DWL: combine into array |
| `12` | `dataprocessscript` | Keep as DataWeave script (convert Groovy) |
| `16` | `dataprocessxslt` | XSLT asset or convert to DWL |
| `1` | `dataprocessreplace` | DWL: `replace` function |

**Evidence – Groovy script (shape44, shape85):**
```xml
<step processtype="12">
  <dataprocessscript language="groovy" useCache="true">
    <script>
      String fullURL = props.getProperty("document.dynamic.userdefined.DDP_NextURL");
      String baseURL = ExecutionUtil.getDynamicProcessProperty("DPP_SummitBaseURL");
      String extractedPath = fullURL.replace(baseURL, "");
      props.setProperty("document.dynamic.userdefined.DDP_ResourcePath", extractedPath);
    </script>
  </dataprocessscript>
</step>
```

→ DWL:
```dataweave
%dw 2.0
output application/java
---
vars.DDP_NextURL replace vars.DPP_SummitBaseURL with ""
```

**Evidence – Document split (shape12, shape17):**
```xml
<step processtype="8">
  <documentsplit profileType="json">
    <SplitOptions>
      <JSONOptions linkElementKey="6" linkElementName="ArrayElement1 (Root/Object/data/Array/ArrayElement1)"/>
    </SplitOptions>
  </documentsplit>
</step>
```

→ DWL (for-each/scatter-gather):
```dataweave
%dw 2.0
output application/json
---
payload.data  // iterate with for-each in Mule
```

**Evidence – Search/Replace (shape72, shape76, shape78):**
```xml
<step processtype="1">
  <dataprocessreplace replacewith="'" texttofind="&quot;" searchCharacterLimit="1024"/>
</step>
```

→ DWL:
```dataweave
%dw 2.0
output application/json
---
payload replace "\"" with "'"
```

### 5d. `shapetype="documentproperties"` → set-variable or set-payload

**Tags to read:**
- `configuration/documentproperties/documentproperty`:
  - `@propertyId` → target variable name.
  - `sourcevalues/parametervalue/@valueType` → source type.
  - `sourcevalues/parametervalue/[child]` → value expression.

**Evidence (shape34 – first shape after start):**
```xml
<documentproperty propertyId="process.DPP_ProcessName">
  <sourcevalues>
    <parametervalue valueType="execution">
      <executionparameter executionproperty="Process Name"/>
    </parametervalue>
  </sourcevalues>
</documentproperty>

<documentproperty propertyId="dynamicdocument.Authorization">
  <sourcevalues>
    <parametervalue valueType="process">
      <processparameter processproperty="DPP_JwtToken"/>
    </parametervalue>
  </sourcevalues>
</documentproperty>
```

→ Mule:
```xml
<set-variable variableName="DPP_ProcessName" value="#[flow.name]"/>
<set-variable variableName="Authorization"   value="#[vars.DPP_JwtToken]"/>
```

### 5e. `shapetype="decision"` → Mule choice router condition (DWL expression)

**Tags to read:**
- `configuration/decision/@comparison` → `equals`, `notequals`, `greaterthan`, etc.
- Two `decisionvalue` children: left side and right side.
- Each `decisionvalue/@valueType` → where the value comes from.

**Evidence (shape51 – pagination check):**
```xml
<decision comparison="notequals">
  <decisionvalue valueType="profile">
    <profileelement elementName="nextPageURL (Root/Object/metadata/Object/nextPageURL)"/>
  </decisionvalue>
  <decisionvalue valueType="static">
    <staticparameter staticproperty=""/>
  </decisionvalue>
</decision>
```

→ Mule choice DWL condition:
```dataweave
#[payload.metadata.nextPageURL != ""]
```

**Evidence (shape60 – token expiry):**
```xml
<decision comparison="greaterthan">
  <decisionvalue valueType="date">
    <dateparameter dateparametertype="relative" datetimemask="yyyyMMdd HHmmss">
      <datedelta sign="minus" unit="minutes" value="40"/>
    </dateparameter>
  </decisionvalue>
  <decisionvalue valueType="process">
    <processparameter processproperty="DPP_TokenTime"/>
  </decisionvalue>
</decision>
```

→ Mule:
```dataweave
#[(now() - |PT40M|) > vars.DPP_TokenTime as DateTime]
```

### 5f. `shapetype="notify"` → Mule logger

```xml
<notify><notifyMessage>data: {1}</notifyMessage><notifyMessageLevel>INFO</notifyMessageLevel></notify>
```

→ `<logger level="INFO" message="#['data: ' ++ vars.DDP_ResourcePath]"/>`

---

## 6. Input Mapping Strategies (Boomi palette → Mule)

The key is to consistently resolve each `parametervalue/@valueType` to a Mule expression.

### Master valueType mapping table

| Boomi `valueType` | Boomi element | Mule 4 expression |
|-------------------|--------------|-------------------|
| `process` | `<processparameter processproperty="X">` | `vars.X` |
| `static` | `<staticparameter staticproperty="val">` | `"val"` (literal) |
| `current` | _(no child, current doc)_ | `payload` |
| `definedparameter` | `<definedprocessparameter propertyLabel="PROP">` | `p('PROP')` |
| `crossref` | `<crossrefparameter crossRefTableId="..." outputParamName="EndpointURI">` | lookup in config / Object Store |
| `execution` | `<executionparameter executionproperty="Process Name">` | `flow.name` / `correlationId` |
| `track` | `<trackparameter propertyId="meta.base.catcherrorsmessage">` | `error.description` / `attributes.statusCode` |
| `documentcache` | `<documentcacheparameter docCache="..." elementName="...">` | Mule Object Store key lookup |
| `profile` | `<profileelement elementName="field (path/to/field)">` | `payload.path.to.field` (parse from elementName) |
| `date` | `<dateparameter dateparametertype="current" datetimemask="yyyyMMdd HHmmss">` | `now() as String {format: "yyyyMMdd HHmmss"}` |
| `date` (relative) | `<datedelta sign="minus" unit="minutes" value="40">` | `now() - |PT40M|` |

### Evidence – multi-source documentproperty (shape65 – JWT token)

```xml
<documentproperty propertyId="process.DPP_JwtToken">
  <sourcevalues>
    <parametervalue key="2" valueType="static">
      <staticparameter staticproperty="Bearer "/>
    </parametervalue>
    <parametervalue key="1" valueType="profile">
      <profileelement elementName="jwtToken (Root/Object/jwtToken)"/>
    </parametervalue>
  </sourcevalues>
</documentproperty>
```

Multi-source = string concatenation in order of `@key`:

→ `vars.DPP_JwtToken = "Bearer " ++ payload.jwtToken`

### Evidence – crossref lookup (shape36 – resource path)

```xml
<documentproperty propertyId="dynamicdocument.DDP_ResourcePath">
  <sourcevalues>
    <parametervalue valueType="crossref">
      <crossrefparameter crossRefTableId="24b3506f-..." outputParamName="EndpointURI">
        <inputs>
          <parametervalue elementToSetName="Expression" valueType="static">
            <staticparameter staticproperty="ApexSummitAIAuthentication"/>
          </parametervalue>
        </inputs>
      </crossrefparameter>
    </parametervalue>
  </sourcevalues>
</documentproperty>
```

→ Mule: Look up `EndpointURI` from an external cross-reference table (name `ExternalEndpoints`, ID `24b3506f-4857-4d52-a480-2c6c34de4d25`) by key `ApexSummitAIAuthentication`. In Mule, implement as a config lookup Map or Object Store:

```dataweave
#[Boomi::crossref('ExternalEndpoints', 'ApexSummitAIAuthentication', 'EndpointURI')]
// → map to: p('endpoints.ApexSummitAIAuthentication.EndpointURI')
```

### documentcache lookup

```xml
<documentcacheparameter docCache="69b98da4-..." docCacheIndex="1"
    elementName="d_u_name (Root/Object/data/Array/ArrayElement1/Object/d_u_name)">
  <cacheKeyValues>
    <cacheKeyValue cacheKeyId="5">
      <parametervalue valueType="profile">
        <profileelement elementName="BusinessGroup (Report_Data/Report_Entry/BusinessGroup)"/>
      </parametervalue>
    </cacheKeyValue>
  </cacheKeyValues>
</documentcacheparameter>
```

→ Mule Object Store or enricher lookup using the key value (`payload.reportData.reportEntry.businessGroup`) to return `d_u_name`.

---

## 7. Trigger Processes and How to Identify Them

### Key rule: inspect the start shape's configuration child

```xpath
//shape[@shapetype='start']/configuration/*[1]
```

| Start config child | Trigger type | Mule 4 |
|--------------------|-------------|--------|
| `<passthroughaction/>` | **No inbound trigger.** Process started by schedule or manual/API call outside. | `scheduler:scheduler` (if schedule) or stand-alone flow. |
| `<noaction/>` | Same as passthrough. | Same. |
| `<connectoraction actionType="Listen" connectorType="...">` | **Inbound listener.** Process triggered by incoming message. | Mule source component (e.g. `http:listener`, `jms:listener`). |
| `<connectoraction actionType="Get" connectorType="...">` | **Polling.** Process polls a source. | Mule polling source with watermark. |

### Evidence from sample files

**Both ApexSummitAIBusinessGroup and ApexSummitAICompany:**
```xml
<shape shapetype="start">
  <configuration>
    <passthroughaction/>
  </configuration>
  <dragpoints>
    <dragpoint toShape="shape34" .../>
  </dragpoints>
</shape>
```

→ Both processes have **no inbound trigger**. They are started by an external scheduler or manual call. In Mule 4 generate:

```xml
<flow name="apexsummitai-businessgroup-flow">
  <scheduler:scheduler>
    <!-- cron or fixed-frequency – fill from deployment metadata or leave as placeholder -->
    <scheduler:fixed-frequency frequency="1" timeUnit="HOURS"/>
  </scheduler:scheduler>
  ...
</flow>
```

### Identifying scheduled processes (supplemental data)

Boomi does **not** embed schedule details in the process Component XML. Check for a separate `Component type="schedule"` in the ZIP, or a `schedules` section in the atom/molecule configuration export.

If no schedule metadata is found: emit a placeholder scheduler and add a comment `<!-- set schedule from Boomi deployment configuration -->`.

---

## 8. Subprocess Calls – Tags to Identify

### Boomi shape: `processroute`

```xpath
//shape[@shapetype='processroute']
```

**Configuration:**
```xpath
./configuration/processroutecall
```

| Attribute | Meaning |
|-----------|---------|
| `@processRouteId` | UUID of the process route component (e.g. `resource::rout:a468768d-...`). |
| `@processRouteName` | Human-readable route name (e.g. `Common Process Route`). |
| `@wait` | If `true`, Mule flow-ref waits for subprocess to finish. |
| `@abort` | If `true`, parent aborts on subprocess error. |

**Evidence (shape42 in ApexSummitAIBusinessGroup):**
```xml
<shape shapetype="processroute" userlabel="HR_Process_Notification_Update">
  <configuration>
    <processroutecall
        processRouteId="resource::rout:a468768d-a582-4f26-a64b-3c863ae27b92"
        processRouteName="Common Process Route"
        routeType="processroute"
        wait="true" abort="true">
      <returnpaths/>
      <routeParameter key="1" valueType="static">
        <staticparameter staticproperty="HR_Process_Notification_Update"/>
      </routeParameter>
    </processroutecall>
  </configuration>
</shape>
```

### How to derive subprocess name

1. Check `routeParameter` children. `valueType="static"` with `staticparameter/@staticproperty` gives the **process name** being called (e.g. `"HR_Process_Notification_Update"`).
2. Alternatively use `@processRouteName` as the route group name.
3. Look up `processRouteId` in a process route component XML (if present in ZIP) to get the actual process names in the route.

→ Mule 4: generate `<flow-ref name="hr-process-notification-update-flow"/>` using `staticproperty` value (normalized to flow name convention).

### `flowcontrol` – parallel/forEach

```xpath
//shape[@shapetype='flowcontrol']
```

**Evidence (shape16, shape19):**
```xml
<flowcontrol chunkStyle="threadOnly" chunks="0" forEachCount="1"/>
```

→ Mule: `<foreach>` scope (when `forEachCount="1"`) or `<parallel-foreach>` (when chunked). Each shape after flowcontrol in the chain is the loop body.

---

## 9. Boomi Connector → Mule Connector (groupId / artifactId)

### Evidence-based table

Derived from `connectorType` values and `ConnectionOverride/@xpath` prefix in these files and common Boomi projects:

| Boomi `connectorType` | `actionType(s)` | XPath hint | Mule connector | `groupId` | `artifactId` | Config type |
|----------------------|----------------|------------|----------------|-----------|--------------|-------------|
| `http` | `Get`, `Send`, `Listen` | `HttpSettings` | HTTP Connector | `org.mule.connectors` | `mule-http-connector` | `http:request-config` / `http:listener-config` |
| `sftp` | `Get`, `Send`, `Listen` | `SFTPSettings` | SFTP Connector | `org.mule.connectors` | `mule-sftp-connector` | `sftp:config` |
| `mail` | `Send` | `MailSettings` | Email Connector | `org.mule.connectors` | `mule-email-connector` | `smtp:config` |
| `database` / `officialboomi-*-dbv2*` | `QUERY`, `EXECUTE`, `STOREDPROCEDURE` | `DatabaseSettings` | DB Connector | `org.mule.connectors` | `mule-db-connector` | `db:config` |
| `jms` | `Send`, `Listen` | `JmsSettings` | JMS Connector | `org.mule.connectors` | `mule-jms-connector` | `jms:config` |
| `salesforce` | `Query`, `Insert`, `Upsert` | `SalesforceSettings` | Salesforce Connector | `com.mulesoft.connectors` | `mule-salesforce-connector` | `salesforce:sfdc-config` |
| `wss` | `Send`, `Listen` | `WSSSettings` | WebSocket Connector | `com.mulesoft.connectors` | `mule-websockets-connector` | `wss:config` |
| `amazons3` / `aws-s3` | `Get`, `Put` | `S3Settings` | Amazon S3 Connector | `com.mulesoft.connectors` | `mule-amazon-s3-connector` | `s3:config` |

### POM snippet template

```xml
<!-- For http connector -->
<dependency>
  <groupId>org.mule.connectors</groupId>
  <artifactId>mule-http-connector</artifactId>
  <version>1.9.1</version>
  <classifier>mule-plugin</classifier>
</dependency>

<!-- For sftp connector -->
<dependency>
  <groupId>org.mule.connectors</groupId>
  <artifactId>mule-sftp-connector</artifactId>
  <version>1.5.1</version>
  <classifier>mule-plugin</classifier>
</dependency>
```

### Implementation strategy

1. Maintain a YAML mapping file (e.g. `configs/connector_mapping.yaml`) keyed by `connectorType`.
2. Each entry has: `mule_connector`, `groupId`, `artifactId`, `default_version`, `config_template`.
3. Tool reads the YAML; on unknown `connectorType`, fall back to `custom` / emit warning.
4. Versions should be configurable (not hardcoded) to support different Mule runtime versions.

---

## 10. RAML Equivalent – Identifying API-Like Processes in Boomi

### Boomi has no built-in RAML

API exposure in Boomi is implicit. To extract "RAML-equivalent" metadata, scan for:

### 10a. Inbound HTTP listener (API entry point)

```xpath
//shape[@shapetype='start']/configuration/connectoraction[@actionType='Listen'][@connectorType='http']
```

Or (first shape after start is HTTP listen):
```xpath
//shape[@shapetype='connectoraction'][@position='first-after-start']
   /configuration/connectoraction[@actionType='Listen']
```

**Evidence from samples:** Neither `ApexSummitAIBusinessGroup` nor `ApexSummitAICompany` is an API (both have `passthroughaction` start). They are orchestration processes. Processes with HTTP listen would look like:

```xml
<shape shapetype="start">
  <configuration>
    <connectoraction actionType="Listen" connectorType="http" connectionId="..." operationId="..."/>
  </configuration>
</shape>
```

### 10b. API path and method from connector operation

If the process XML includes a reference to an HTTP operation component (by `operationId`), locate it in the ZIP to find path and method. Otherwise, derive from `documentproperty` that sets `connector.http.path`, `connector.http.method`, etc.

**Pattern (from outbound HTTP in samples):**
```xml
<documentproperty propertyId="dynamicdocument.DDP_ResourcePath">
  <!-- value is the relative path set via crossref -->
</documentproperty>
```

The `DDP_ResourcePath` pattern becomes the API path. In combination with `actionType` (Get→GET, Send→POST/PUT), the method can be derived.

### 10c. Request/response schema from profile references

```xpath
//profileelement/@profileId
//profileelement/@profileType  <!-- profile.json or profile.xml -->
//profileelement/@elementName  <!-- e.g. "nextPageURL (Root/Object/metadata/Object/nextPageURL)" -->
```

**Evidence (multiple shapes):**
```xml
<profileelement elementName="nextPageURL (Root/Object/metadata/Object/nextPageURL)"
    profileId="706256df-e9e5-46fa-80dc-68d33f943dee" profileType="profile.json"/>
<profileelement elementName="jwtToken (Root/Object/jwtToken)"
    profileId="75424517-4ba1-4629-8293-d035550fde46" profileType="profile.json"/>
<profileelement elementName="BusinessGroup (Report_Data/Report_Entry/BusinessGroup)"
    profileId="05a7cf35-10d5-4ff2-bf98-30d5e19f63b5" profileType="profile.xml"/>
```

Locate the Profile component (by `profileId`) in the ZIP. If present, its JSON Schema or XSD gives you the RAML `body` / `type` definition.

### 10d. RAML generation algorithm

1. For each process with `connectoraction Listen` as first shape → candidate for RAML resource.
2. Read HTTP method from operation config or `actionType`.
3. Read path from `DDP_ResourcePath` pattern or operation config.
4. Read request profile (incoming document profile) and response profile if declared.
5. Emit RAML 1.0 or OAS 3.0 resource entry:

```yaml
/apex-summit-ai/authenticate:
  post:
    description: "Authenticate with ApexSummitAI"
    body:
      application/json:
        type: ApexAuthRequest
    responses:
      200:
        body:
          application/json:
            type: ApexAuthResponse
```

---

## Summary Reference Table

| # | Topic | Primary Boomi Tag(s) | Key Attribute(s) | Mule 4 Output |
|---|-------|----------------------|-----------------|---------------|
| 1 | POM dependencies | `connectoraction`, `ConnectionOverride` | `@connectorType`, field `@xpath` prefix | `pom.xml` `<dependency>` per connector |
| 2 | Flow connector list | `shapes/shape`, `dragpoints/dragpoint`, `connectoraction` | `@shapetype`, `@connectorType`, `@actionType`, `@toShape` | Ordered connector list per process |
| 3 | Global config XML | `ConnectionOverride`, `field` | `@id`, `@xpath` prefix | `http:request-config`, `sftp:config`, etc. |
| 4 | YAML variables | `OverrideableDefinedProcessPropertyValue`, `documentproperty` | `@name`, `@propertyId` prefix | `application.yaml` property keys |
| 5 | DWL scripts | `message`, `map`, `dataprocess/step`, `documentproperties`, `decision` | `@processtype`, `@mapId`, `msgTxt`, `@comparison` | `.dwl` file or inline transform per step |
| 6 | Input mappings | `parametervalue`, `sourcevalues` | `@valueType`, child element | DWL expression / vars / payload / p() |
| 7 | Triggers | `start/configuration/*` | `passthroughaction`, `connectoraction @actionType="Listen"` | `scheduler:scheduler` or listener source |
| 8 | Subprocess calls | `shape[@shapetype='processroute']`, `processroutecall` | `@processRouteName`, `routeParameter`, `staticproperty` | `<flow-ref name="..."/>` |
| 9 | Connector mapping | `connectorType` + `ConnectionOverride field @xpath` | xpath prefix: `HttpSettings`, `SFTPSettings`, etc. | `groupId`, `artifactId` in pom.xml |
| 10 | RAML equivalent | `connectoraction Listen`, `profileelement`, `documentproperty connector.http.*` | `@profileId`, `@elementName`, `@actionType` | RAML 1.0 / OAS 3.0 resource fragments |

---

## Appendix: Common Property ID Prefixes

| Prefix | Scope | Mule 4 equivalent |
|--------|-------|-------------------|
| `process.DPP_*` | Process-level runtime variable | `vars.DPP_*` (flow variable) |
| `dynamicdocument.*` | Document-scoped dynamic property | `vars.*` or HTTP header attribute |
| `connector.http.*` | HTTP connector config (path, method, headers) | `http:request` params |
| `connector.sftp.*` | SFTP connector config (directory, filename) | `sftp:write` params |
| `connector.mail.*` | Mail connector config (to, from, subject, body) | `email:send` params |
| `meta.base.*` | Boomi system metadata | `error.*` / `attributes.*` |

---

## Appendix: Shape Types to Mule Component Quick Map

| Boomi `shapetype` | Mule 4 component |
|-------------------|-----------------|
| `start` + `passthroughaction` | `scheduler:scheduler` or no-source flow |
| `start` + `connectoraction Listen` | source listener (http:listener, jms:listener, etc.) |
| `connectoraction` (Get/Send) | `http:request`, `sftp:write`, `db:select`, etc. |
| `documentproperties` | `set-variable` or `set-payload` |
| `message` | `ee:transform` set-payload (DWL from template) |
| `map` | `ee:transform` (DWL from Map component) |
| `dataprocess` split (8) | `foreach` scope or DWL split |
| `dataprocess` combine (9) | DWL combine / `collection-aggregator` |
| `dataprocess` script (12) | `ee:transform` (convert Groovy → DWL) |
| `dataprocess` XSLT (16) | XSLT asset or `ee:transform` |
| `dataprocess` replace (1) | `ee:transform` with `replace` DWL function |
| `decision` | `choice` router with DWL condition |
| `branch` | `scatter-gather` or separate route |
| `catcherrors` | `try` scope + `error-handler` |
| `flowcontrol` | `foreach` or `parallel-foreach` scope |
| `processroute` | `flow-ref` to subflow |
| `notify` | `logger` |
| `doccacheload` | Mule Object Store `put` |
| `doccacheretrieve` | Mule Object Store `retrieve` |
| `doccacheremove` | Mule Object Store `remove` |
| `stop` (continue=true) | End of flow branch (no explicit Mule tag needed) |
